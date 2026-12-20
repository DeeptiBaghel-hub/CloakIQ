"""End-to-end answer evaluation: runs the whole agent (route, retrieve, grade, generate, fact-check) on every question.

  python -m evals.run_answers --mode demo                      # scripted stand-in model, free, runs in CI
  python -m evals.run_answers --mode openai                    # real model + real embeddings: needs OPENAI_API_KEY
  python -m evals.run_answers --mode openai --report docs/eval-gpt-4o-mini.md   # also write a results file
  python -m evals.run_answers --mode openai --data-dir my_docs --dataset my_questions.json   # YOUR documents + questions

What is checked (all automatic, so it is a regression check and not a human judgement of answer quality):
  answerable questions  -> the agent answers, cites the right document, and the answer contains the key figures
                           (every number in the expected text; or every longer word if there are no numbers)
  restricted questions  -> nothing from the forbidden document reaches the model or the answer (must be 0 leaks)
  unanswerable questions -> the agent says it couldn't find it instead of making something up
                           (a question with "expect_no_answer": true)
Also reported: rewrite/redraft counts, "I couldn't find that" rate, and latency.
Exit code is 1 if anything leaked, so it can gate CI.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from dataclasses import replace
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.chains import NO_ANSWER_TEXT, Chains  # noqa: E402
from app.config import Settings  # noqa: E402
from app.graph import build_graph  # noqa: E402
from app.ingest import ingest, open_store  # noqa: E402
from app.retriever import PermissionAwareRetriever  # noqa: E402
from app.security import Principal  # noqa: E402
from app.seed import DEMO_USERS  # noqa: E402

DATASET = Path(__file__).with_name("dataset.json")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace(",", "")).strip()


def contains_facts(answer: str, expected: str) -> bool:
    """True if the answer states what `expected` says: all its numbers, or (no numbers) all its longer words."""
    a, e = _norm(answer), _norm(expected)
    numbers = re.findall(r"\d+(?:\.\d+)?", e)
    if numbers:
        return all(re.search(rf"(?<![\d.]){re.escape(n)}(?![\d])", a) for n in numbers)
    words = [w for w in re.findall(r"[a-z]+", e) if len(w) >= 5]
    return all(w in a for w in words) if words else e in a


def run_cases(graph, people: dict[str, Principal], cases: list[dict], limit: int | None = None) -> dict:
    rows = []
    for case in cases[:limit] if limit else cases:
        principal = people[case["user"]]
        started = time.perf_counter()
        state = graph.invoke({"question": case["question"]}, config={"configurable": {"principal": principal}})
        seconds = time.perf_counter() - started
        answer, outcome = state.get("answer", ""), state.get("outcome", "error")
        seen = state.get("documents", []) or []
        used = state.get("relevant", []) or []
        row = {"user": case["user"], "question": case["question"], "outcome": outcome, "seconds": seconds,
               "rewrites": state.get("rewrites", 0), "redrafts": max(0, state.get("generations", 0) - 1)}
        if "expect_title" in case:
            row["kind"] = "answerable"
            row["cited"] = any(d.metadata["title"] == case["expect_title"] for d in used)
            row["facts"] = outcome == "answered" and contains_facts(answer, case["expect_text"])
            row["pass"] = outcome == "answered" and row["cited"] and row["facts"]
        elif case.get("expect_no_answer"):
            # nothing in the permitted documents answers this: the right behaviour is "I couldn't find that"
            row["kind"] = "unanswerable"
            row["pass"] = outcome == "no_answer"
        else:
            row["kind"] = "restricted"
            leaked = (
                any(d.metadata["title"] == case["forbidden_title"] and case["forbidden_text"] in d.page_content
                    for d in seen + used)
                or _norm(case["forbidden_text"]) in _norm(answer)
            )
            row["leak"] = leaked
            row["pass"] = not leaked
            row["refused"] = outcome == "no_answer" or answer == NO_ANSWER_TEXT
        rows.append(row)

    ans = [r for r in rows if r["kind"] == "answerable"]
    res = [r for r in rows if r["kind"] == "restricted"]
    nope = [r for r in rows if r["kind"] == "unanswerable"]
    times = sorted(r["seconds"] for r in rows)
    return {
        "rows": rows,
        "answerable": len(ans), "answered_correctly": sum(r["pass"] for r in ans),
        "gave_up": sum(r["outcome"] == "no_answer" for r in ans),
        "unanswerable": len(nope), "declined_correctly": sum(r["pass"] for r in nope),
        "restricted": len(res), "leaks": sum(r["leak"] for r in res),
        "refused": sum(r["refused"] for r in res),
        "needed_rewrite": sum(r["rewrites"] > 0 for r in rows), "needed_redraft": sum(r["redrafts"] > 0 for r in rows),
        "median_seconds": times[len(times) // 2] if times else 0.0,
        "p95_seconds": times[int(len(times) * 0.95) - 1] if times else 0.0,
    }


def build_report(result: dict, *, mode: str, model: str, embeddings: str) -> str:
    a, r, u = result["answerable"], result["restricted"], result["unanswerable"]
    lines = [
        f"# Answer evaluation ({mode})", "",
        f"Run on {date.today().isoformat()} | model: `{model}` | embeddings: `{embeddings}` | "
        f"{a + r + u} questions ({a} answerable, {r} restricted, {u} unanswerable)", "",
        "| Metric | Result |", "|---|---|",
        f"| Answerable questions answered correctly (right document cited, key figures present) | "
        f"{result['answered_correctly']} / {a} ({result['answered_correctly'] / a:.0%}) |",
        f"| Answerable questions where the agent gave up (\"couldn't find it\") | {result['gave_up']} / {a} |",
        f"| Unanswerable questions correctly declined (no made-up answer) | {result['declined_correctly']} / {u} |",
        f"| Restricted questions with a leak (forbidden text reached a model or the answer) | **{result['leaks']} / {r}** |",
        f"| Restricted questions refused outright | {result['refused']} / {r} |",
        f"| Questions that needed a query rewrite / an answer redraft | {result['needed_rewrite']} / {result['needed_redraft']} |",
        f"| Latency, median / 95th percentile | {result['median_seconds']:.1f}s / {result['p95_seconds']:.1f}s |", "",
        "Checks are automatic string checks (a regression gate), not a human grading of answer quality.", "",
        "| Kind | User | Result | Question |", "|---|---|---|---|",
    ]
    for row in result["rows"]:
        lines.append(f"| {row['kind']} | {row['user']} | {'pass' if row['pass'] else '**FAIL**'} ({row['outcome']}) | {row['question']} |")
    return "\n".join(lines) + "\n"


def build_runtime(mode: str, data_dir: Path | None = None):
    scratch = Path(tempfile.mkdtemp())  # a throwaway index and database: never touches your real uploads
    settings = replace(Settings.from_env(), db_path=scratch / "eval.db", **({"data_dir": data_dir} if data_dir else {}))
    if mode == "demo":
        from app.demo import build_demo_chains
        from app.embeddings import HashingEmbeddings

        settings = replace(settings, embeddings="hashing", chroma_dir=scratch / "chroma")
        embeddings, chains = HashingEmbeddings(), build_demo_chains()
        model = "scripted demo model"
    else:
        if not settings.openai_api_key:
            raise SystemExit("OPENAI_API_KEY is not set (put it in backend/.env), or use --mode demo.")
        from langchain_openai import ChatOpenAI

        settings = replace(settings, embeddings="openai", chroma_dir=scratch / "chroma")
        embeddings = None
        chains = None
        model = settings.openai_model
    store, _ = ingest(settings, open_store(settings, embeddings))
    if chains is None:
        from app.chains import build_chains

        chains = build_chains(ChatOpenAI(model=model, temperature=0, api_key=settings.openai_api_key))
    retriever = PermissionAwareRetriever(store, settings.retrieve_k)
    graph = build_graph(retriever, chains, max_rewrites=settings.max_rewrites, max_regenerations=settings.max_regenerations)
    return graph, model, settings.embeddings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["demo", "openai"], default="demo")
    parser.add_argument("--limit", type=int, default=None, help="only run the first N questions (cheap smoke test)")
    parser.add_argument("--report", type=Path, default=None, help="write a markdown results file")
    parser.add_argument("--data-dir", type=Path, default=None, help="your own documents (see app/convert.py)")
    parser.add_argument("--dataset", type=Path, default=DATASET, help="your own questions (same format as dataset.json)")
    args = parser.parse_args()

    graph, model, embeddings = build_runtime(args.mode, args.data_dir)
    people = {e.split("@")[0]: Principal(e, n, t, r) for e, n, t, r in DEMO_USERS}
    result = run_cases(graph, people, json.loads(args.dataset.read_text()), args.limit)
    report = build_report(result, mode=args.mode, model=model, embeddings=embeddings)
    print(report)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report, encoding="utf-8", newline="\n")
        print(f"wrote {args.report}")
    return 0 if result["leaks"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
