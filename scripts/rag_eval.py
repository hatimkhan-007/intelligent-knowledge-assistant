"""Evaluate retrieval + grounded answering on a question set, and help tune the relevance threshold.

Live (real Gemini + ChromaDB, uses a temporary database, needs GEMINI_API_KEY):
    python -m scripts.rag_eval
    python -m scripts.rag_eval --docs knowledge_docs --cases eval/questions.json \
                               --markdown docs/LIVE_OUTPUTS.md --delay 4

Each case is checked for: grounded or refused as expected, the right source file (and page),
and key facts in the answer. It also prints the best retrieval distance per question and
suggests a MAX_DISTANCE that separates answerable from unanswerable questions.
"""
import argparse
import json
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class CaseResult:
    case: dict
    answer: str
    sources: list[dict]
    grounded: bool
    best_distance: float | None
    kept: int
    problems: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.problems


def load_cases(path: Path) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check(case: dict, answer: str, sources: list[dict], grounded: bool) -> list[str]:
    problems = []
    if case["answerable"]:
        if not grounded:
            problems.append("should have been answered from the knowledge base but was refused")
        found = {s["source"] for s in sources}
        for want in case.get("expect_sources", []):
            if want not in found:
                problems.append(f"expected source {want} missing (got {sorted(found) or 'none'})")
        pages = {s["page"] for s in sources}
        for page in case.get("expect_pages", []):
            if page not in pages:
                problems.append(f"expected page {page} missing (got {sorted(p for p in pages if p)})")
        for fact in case.get("must_contain", []):
            if fact.lower() not in answer.lower():
                problems.append(f"answer lacks expected fact '{fact}'")
    else:
        if grounded or sources:
            problems.append("should have been refused but the bot answered with sources")
    return problems


def evaluate(rag, cases: list[dict], delay: float = 0.0, skip_semantic: bool = False,
             on_result=None) -> list[CaseResult]:
    results = []
    for case in cases:
        if skip_semantic and case.get("semantic"):
            continue
        r = rag.answer(case["question"])
        rt = r.retrieval
        res = CaseResult(case, r.answer, r.sources, r.used_knowledge_base,
                         rt.best_distance if rt else None, len(rt.chunks) if rt else 0,
                         check(case, r.answer, r.sources, r.used_knowledge_base))
        results.append(res)
        if on_result:
            on_result(res)
        if delay:
            time.sleep(delay)
    return results


def suggest_threshold(results: list[CaseResult]) -> str:
    good = [r.best_distance for r in results if r.case["answerable"] and r.best_distance is not None]
    bad = [r.best_distance for r in results if not r.case["answerable"] and r.best_distance is not None]
    if not good or not bad:
        return "Not enough data to suggest MAX_DISTANCE."
    hi, lo = max(good), min(bad)
    if hi < lo:
        return (f"Best distance of answerable questions: up to {hi:.3f}; of unanswerable ones: from "
                f"{lo:.3f}. A MAX_DISTANCE around {(hi + lo) / 2:.2f} separates them.")
    return (f"Overlap: some answerable questions reach {hi:.3f} while some unanswerable ones start at "
            f"{lo:.3f}. No single MAX_DISTANCE separates them; the refusal rule in the prompt must "
            f"do the rest. Consider a MAX_DISTANCE just above {hi:.2f} and review the failures.")


def format_line(res: CaseResult) -> str:
    dist = f"{res.best_distance:.3f}" if res.best_distance is not None else "n/a"
    flag = "PASS" if res.passed else "FAIL"
    return f"[{flag}] {res.case['kind']:<11} best_distance={dist} kept={res.kept}  {res.case['question']}"


def format_markdown(results: list[CaseResult], title: str, intro: str) -> str:
    out = [f"# {title}", "", intro, ""]
    for kind in dict.fromkeys(r.case["kind"] for r in results):
        out += [f"## {kind.replace('_', ' ').title()}", ""]
        for res in (r for r in results if r.case["kind"] == kind):
            dist = f"{res.best_distance:.3f}" if res.best_distance is not None else "n/a"
            srcs = ", ".join(f"{s['source']}" + (f" (page {s['page']})" if s["page"] else "")
                             for s in res.sources) or "none"
            out += [f"**Q:** {res.case['question']}", "",
                    f"**A:** {res.answer}", "",
                    f"- Sources: {srcs}",
                    f"- Grounded in knowledge base: {res.grounded} | best distance: {dist} | "
                    f"chunks given to the model: {res.kept}",
                    f"- Check: {'PASS' if res.passed else 'FAIL - ' + '; '.join(res.problems)}", ""]
    passed = sum(r.passed for r in results)
    out += ["---", f"**{passed}/{len(results)} checks passed.** {suggest_threshold(results)}", ""]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docs", type=Path, default=None, help="knowledge folder (default: KNOWLEDGE_DOCS_DIR)")
    ap.add_argument("--cases", type=Path, default=Path("eval/questions.json"))
    ap.add_argument("--markdown", type=Path, default=None, help="also write the transcript here")
    ap.add_argument("--delay", type=float, default=4.0, help="seconds between questions (free-tier limits)")
    args = ap.parse_args()

    from dataclasses import replace

    from app.config import Config
    from app.services.container import build_services
    from app.utils.logging_setup import setup_logging

    cfg = Config()
    setup_logging("WARNING")
    cfg.validate()
    with tempfile.TemporaryDirectory() as tmp:
        cfg = replace(cfg, chroma_dir=Path(tmp) / "chroma", chroma_collection="rag_eval",
                      knowledge_dir=args.docs or cfg.knowledge_dir)
        svc = build_services(cfg)
        print(f"Indexing {cfg.knowledge_dir} with {cfg.embedding_model} ...")
        summary = svc.ingestion.ingest_directory()
        print(f"  indexed={list(summary['indexed'])} failed={summary['failed']}")
        print(f"Thresholds: MAX_DISTANCE={cfg.max_distance} RELATIVE_MARGIN={cfg.relative_margin} "
              f"TOP_K={cfg.top_k}\n")
        results = evaluate(svc.rag, load_cases(args.cases), delay=args.delay,
                           on_result=lambda r: print(format_line(r), flush=True))
    for r in results:
        for p in r.problems:
            print(f"   - {r.case['id']}: {p}")
    passed = sum(r.passed for r in results)
    print(f"\n{passed}/{len(results)} passed.\n{suggest_threshold(results)}")
    if args.markdown:
        intro = (f"Live run with chat model `{cfg.chat_model}` and embedding model "
                 f"`{cfg.embedding_model}` ({cfg.embedding_dimensions} dims).")
        args.markdown.write_text(format_markdown(results, "Live RAG outputs", intro), encoding="utf-8")
        print(f"Transcript written to {args.markdown}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
