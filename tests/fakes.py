"""Test doubles for the Gemini client. Nothing here touches the network."""
import hashlib
import math
import re
from types import SimpleNamespace

from google.genai import errors

_PREFIX_WORDS = {"task", "search", "result", "query", "title", "none", "text"}
STOPWORDS = {"the", "a", "an", "is", "are", "was", "were", "of", "to", "in", "on", "at", "and", "or",
             "for", "what", "how", "do", "does", "can", "i", "my", "me", "you", "your", "it", "its",
             "from", "with", "be", "by", "as", "this", "that", "there", "which", "when", "who",
             "if", "any", "about", "get", "will", "so", "up", "out", "than", "then", "have", "has"}


def content_words(text: str) -> list[str]:
    """Lower-cased words minus stop-words, with a crude plural stem (refunds -> refund)."""
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower())
             if w not in _PREFIX_WORDS and w not in STOPWORDS]
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]


def api_error(code: int, status: str = "ERROR", message: str = "boom"):
    cls = errors.ServerError if code >= 500 else errors.ClientError
    return cls(code, {"error": {"message": message, "status": status}})


def reply(text="hello", finish="STOP", block=None):
    return SimpleNamespace(
        text=text, candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name=finish))],
        prompt_feedback=SimpleNamespace(block_reason=SimpleNamespace(name=block)) if block else None)


def hash_vector(text: str, dims: int, scale: float = 3.0) -> list[float]:
    """Bag-of-words hashing: texts sharing words get similar vectors. Deliberately NOT
    unit length (scale) so tests prove our service normalises."""
    v = [0.0] * dims
    for w in content_words(text):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % dims] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n * scale for x in v]


class FakeModels:
    def __init__(self):
        self.generate_calls, self.embed_calls = [], []
        self.generate_script: list = []   # items: response object or Exception, consumed in order
        self.embed_script: list = []
        self.embed_returns_single_vector = False  # simulate "list merged into one vector"
        self.wrong_dims = None
        self.generate_handler = None  # optional callable(model, contents, config) -> response

    def generate_content(self, model, contents, config):
        self.generate_calls.append(SimpleNamespace(model=model, contents=contents, config=config))
        if self.generate_handler and not self.generate_script:
            return self.generate_handler(model, contents, config)
        item = self.generate_script.pop(0) if self.generate_script else reply("fake answer")
        if isinstance(item, Exception):
            raise item
        return item

    def embed_content(self, model, contents, config):
        self.embed_calls.append(SimpleNamespace(model=model, contents=contents, config=config))
        if self.embed_script:
            item = self.embed_script.pop(0)
            if isinstance(item, Exception):
                raise item
        texts = [contents] if isinstance(contents, str) else list(contents)
        dims = self.wrong_dims or config.output_dimensionality
        if self.embed_returns_single_vector and len(texts) > 1:
            texts = texts[:1]
        return SimpleNamespace(embeddings=[
            SimpleNamespace(values=hash_vector(t, dims)) for t in texts])

    def list(self):
        return [SimpleNamespace(name="models/gemini-3.8-flash"),
                SimpleNamespace(name="models/gemini-embedding-2")]


class FakeGenAIClient:
    def __init__(self):
        self.models = FakeModels()


# ----------------------------------------------------------------------------------------
# Stand-in for the LLM used by offline RAG tests. It is NOT a canned-answer table: it reads the
# system prompt the pipeline actually sent, and can only quote sentences that are inside the
# retrieved <context>. It refuses (NO_ANSWER marker) when the context holds nothing relevant.
# It therefore proves the pipeline wiring (retrieve -> prompt -> generate -> parse), not how
# well Gemini follows instructions - that is what `python -m scripts.rag_eval` checks live.
# ----------------------------------------------------------------------------------------
_BLOCK = re.compile(r"\[(\d+)\] \((.*?)\)\n(.*?)(?=\n\n\[\d+\] \(|\n</context>)", re.S)


def _text_of(content) -> str:
    return "".join(getattr(p, "text", "") or "" for p in content.parts)


def extractive_reader(model, contents, config):
    system = getattr(config, "system_instruction", "") or ""
    if isinstance(contents, str):  # query-rewrite call
        last = contents.rsplit("Last user message:", 1)[-1].strip()
        earlier = [l[len("user: "):] for l in contents.split("\n") if l.startswith("user: ")]
        return reply((earlier[-1] + " " if earlier else "") + last)

    question = _text_of(contents[-1])
    if re.fullmatch(r"\W*(hi|hello|hey|thanks|thank you)\W*", question.strip().lower()):
        return reply("Hello! Ask me anything about the knowledge base.")
    blocks = _BLOCK.findall(system)
    if not blocks:
        return reply("[[NO_ANSWER]] The knowledge base has no information on that.")

    # Like a real model, read the whole conversation: earlier user turns resolve "it"/"that".
    q_words = set(content_words(" ".join(_text_of(c) for c in contents if c.role == "user")))
    scored = []
    for number, _where, body in blocks:
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", body):
            overlap = len(q_words & set(content_words(sentence)))
            if overlap >= min(2, max(1, len(q_words))) and sentence.strip():
                scored.append((overlap, int(number), sentence.strip()))
    if not scored:
        return reply("[[NO_ANSWER]] The knowledge base has no information on that.")
    unique = {}
    for item in scored:                       # drop sentences that appear in several chunks
        unique.setdefault(item[2], item)
    best = sorted(unique.values(), key=lambda t: (-t[0], t[1]))[:3]
    best.sort(key=lambda t: t[1])
    return reply(" ".join(f"{sentence} [{number}]" for _o, number, sentence in best))
