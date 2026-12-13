"""Regenerate docs/EXAMPLE_OUTPUTS.md: the real pipeline on knowledge_docs/ with offline stand-ins.

    python -m tests.make_transcript
"""
import tempfile
from pathlib import Path

from tests import sdk_stubs

sdk_stubs.install_missing()

from scripts.rag_eval import evaluate, format_markdown, load_cases  # noqa: E402
from tests.offline_stack import build_stack  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

INTRO = """\
These are **actual outputs** of this project's pipeline on the documents in `knowledge_docs/`
(`support_and_contact.txt`, `account_and_security.txt`, `plans_and_billing.txt`,
`student_portal_guide.pdf`). Real code ran for: file parsing, chunking, the embedding service,
ChromaDB storage and search, distance filtering, prompt building, answer parsing and source
citation.

**Two components are offline stand-ins, because this environment has no network:**
the embedding model is a word-hashing function and the language model is an *extractive reader*
that can only quote sentences present in the context it is sent (it is not a lookup of canned
answers; remove a document and the answer disappears). Therefore:
- answers read like quoted document sentences, not fluent Gemini prose;
- meaning-level paraphrases (`semantic` cases) cannot work with word hashing and are skipped here;
- distances are not comparable to real Gemini embeddings.

Run `python -m scripts.rag_eval` with your API key to produce the live version of this file."""

if __name__ == "__main__":
    cases = load_cases(ROOT / "eval" / "questions.json")
    with tempfile.TemporaryDirectory() as tmp:
        stack = build_stack(ROOT / "knowledge_docs", Path(tmp) / "chroma")
        ingest = stack.ingestion.ingest_directory()
        second = stack.ingestion.ingest_directory()
        results = evaluate(stack.rag, cases, skip_semantic=True)
    skipped = [c["question"] for c in cases if c.get("semantic")]
    extra = [
        "", "## Ingestion output", "",
        f"First run: indexed {ingest['indexed']}, failed {ingest['failed']}.", "",
        f"Second run (duplicate ingestion): unchanged {second['unchanged']}, indexed {second['indexed']} "
        f"- no file was embedded again.", "",
        "## Skipped here (need real embeddings, run live)", "", *[f"- {q}" for q in skipped], "",
    ]
    text = format_markdown(results, "Example questions and actual outputs", INTRO)
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "EXAMPLE_OUTPUTS.md").write_text(text + "\n".join(extra), encoding="utf-8")
    passed = sum(r.passed for r in results)
    print(f"{passed}/{len(results)} offline checks passed -> docs/EXAMPLE_OUTPUTS.md")
