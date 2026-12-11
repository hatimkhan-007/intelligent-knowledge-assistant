"""Test doubles for the Gemini client. Nothing here touches the network."""
import hashlib
import math
import re
from types import SimpleNamespace

from google.genai import errors

_PREFIX_WORDS = {"task", "search", "result", "query", "title", "none", "text"}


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
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w not in _PREFIX_WORDS:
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

    def generate_content(self, model, contents, config):
        self.generate_calls.append(SimpleNamespace(model=model, contents=contents, config=config))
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
