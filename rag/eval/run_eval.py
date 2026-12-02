import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

here = Path(__file__).parent
# search.py and answer.py live one folder up, in rag/
sys.path.insert(0, str(here.parent))

from search import search  # noqa: E402
from answer import answer  # noqa: E402

QUESTIONS_PATH = here / "questions.jsonl"
RESULTS_DIR = here / "results"
# must match rule 4 of SYSTEM_PROMPT in answer.py
REFUSAL = "I don't know based on the Powertools docs."


def load_questions():
    with QUESTIONS_PATH.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run(retrieval_only):
    rows = []
    for q in load_questions():
        if retrieval_only:
            hits = search(q["question"])
            result = None
        else:
            result = answer(q["question"], source="eval")
            hits = result["hits"]

        retrieved_sources = [hit["source"] for hit in hits]
        row = {
            "id": q["id"],
            "type": q["type"],
            "question": q["question"],
            "expected_sources": q["expected_sources"],
            "retrieved_ids": [hit["id"] for hit in hits],
            "retrieved_sources": retrieved_sources,
            "scores": [round(hit["score"], 3) for hit in hits],
            # file-level hit; None for out_of_scope questions, which have no expected source
            "hit": any(s in q["expected_sources"] for s in retrieved_sources)
            if q["expected_sources"]
            else None,
            # 1-based position of the first chunk from an expected file; None if missed or out_of_scope
            "rank": next(
                (i for i, s in enumerate(retrieved_sources, start=1) if s in q["expected_sources"]),
                None,
            ),
        }
        if result:
            row.update({
                "answer": result["answer"],
                "refused": result["answer"].strip() == REFUSAL,
                "cost_usd": result["cost_usd"],
                "latency_ms": result["latency_ms"],
                # filled in by hand: Accurate / Partially Accurate / Incorrect / Not Answerable
                "grade": None,
            })
        rows.append(row)
        print(f"{q['id']}  hit={row['hit']}  rank={row['rank']}  {retrieved_sources}")
    return rows


def summarize(rows, retrieval_only):
    scored = [r for r in rows if r["hit"] is not None]
    hits = sum(r["hit"] for r in scored)
    print(f"\nSourceHitRate@3: {hits}/{len(scored)} = {hits / len(scored):.1%}")
    # stricter views of the same retrieval: is the right file first, and how far down is it on average?
    top1 = sum(r["rank"] == 1 for r in scored)
    mrr = sum(1 / r["rank"] for r in scored if r["rank"]) / len(scored)
    print(f"Hit@1:           {top1}/{len(scored)} = {top1 / len(scored):.1%}")
    print(f"MRR:             {mrr:.3f}")
    for r in scored:
        if not r["hit"]:
            print(f"  miss {r['id']}: expected {r['expected_sources']}, got {r['retrieved_sources']}")

    if retrieval_only:
        return

    out = [r for r in rows if r["type"] == "out_of_scope"]
    ins = [r for r in rows if r["type"] == "in_scope"]
    print(
        f"Refusals: out_of_scope {sum(r['refused'] for r in out)}/{len(out)} refused, "
        f"in_scope {sum(r['refused'] for r in ins)}/{len(ins)} falsely refused"
    )
    latencies = [r["latency_ms"]["total"] for r in rows]
    print(
        f"Cost: ${sum(r['cost_usd'] for r in rows):.4f}   "
        f"Latency p50/max: {statistics.median(latencies) / 1000:.1f}s / {max(latencies) / 1000:.1f}s"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the eval set")
    parser.add_argument("--retrieval-only", action="store_true", help="score retrieval only (no Claude calls, free)")
    args = parser.parse_args()

    rows = run(args.retrieval_only)

    RESULTS_DIR.mkdir(exist_ok=True)
    mode = "retrieval" if args.retrieval_only else "full"
    out_path = RESULTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-{mode}.jsonl"
    with out_path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    summarize(rows, args.retrieval_only)
    print(f"\nwrote {out_path}")
