import json
import time
from datetime import datetime, timezone
from pathlib import Path
import anthropic
from dotenv import load_dotenv
from search import search

load_dotenv()
client = anthropic.Anthropic()
MODEL = "claude-haiku-5-5"

# git-ignored: logs can contain whatever users type into the app
LOG_PATH = Path(__file__).parent / "logs" / "interactions.jsonl"

# USD per million tokens (input, output); update if Anthropic changes pricing
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5-5": (4.00, 20.00),
}

SYSTEM_PROMPT = """You are a documentation assistant for Powertools for AWS Lambda (Python).

Rules:
1. Answer only from the numbered context passages. Do not use outside knowledge,
   even if you know the answer.
2. Cite each sentence that uses the context with its passage number, like [1].
   Only cite passages you actually used.
3. If the context only partly answers the question, answer that part and say
   what the docs here don't cover.
4. If the context does not answer the question at all, reply exactly:
   I don't know based on the Powertools docs.
5. Plain text only: no markdown headings, bold, or bullet lists. Keep it under
   150 words."""


def build_context(hits):
    # number passages from 1 so the labels match the [n] citations in the answer
    blocks = []
    for n, hit in enumerate(hits, start=1):
        blocks.append(f"[{n}] {hit['source']} — {hit['section']}\n{hit['text']}")
    return "\n\n".join(blocks)


def build_user_message(question, hits):
    return f"Context:\n{build_context(hits)}\n\nQuestion: {question}"


def cost_usd(model, input_tokens, output_tokens):
    # output_tokens includes any thinking tokens, which are billed as output
    in_price, out_price = PRICES[model]
    return (input_tokens * in_price + output_tokens * out_price) / 1_000_000


def log_interaction(question, result, source):
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": source,
        "question": question,
        "model": result["model"],
        "retrieved_ids": [hit["id"] for hit in result["hits"]],
        "scores": [round(hit["score"], 3) for hit in result["hits"]],
        "answer": result["answer"],
        "stop_reason": result["stop_reason"],
        "input_tokens": result["input_tokens"],
        "output_tokens": result["output_tokens"],
        "cost_usd": result["cost_usd"],
        "latency_ms": result["latency_ms"],
    }
    LOG_PATH.parent.mkdir(exist_ok=True)
    # "a" appends, so each query adds one line; utf-8 so Windows doesn't choke on non-ASCII
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def answer(question, k=3, source="cli"):
    # perf_counter is a high-resolution clock meant for measuring durations
    t0 = time.perf_counter()
    hits = search(question, k=k)
    t1 = time.perf_counter()
    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        # low effort: short grounded answers don't need much thinking, and it keeps cost down
        output_config={"effort": "low"},
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": build_user_message(question, hits)}],
    )
    t2 = time.perf_counter()
    # response.content can include thinking blocks; keep only the text
    text = "".join(block.text for block in response.content if block.type == "text")
    usage = response.usage
    result = {
        "answer": text,
        "hits": hits,
        "model": MODEL,
        "stop_reason": response.stop_reason,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cost_usd": cost_usd(MODEL, usage.input_tokens, usage.output_tokens),
        "latency_ms": {
            "retrieval": round((t1 - t0) * 1000),
            "llm": round((t2 - t1) * 1000),
            "total": round((t2 - t0) * 1000),
        },
    }
    log_interaction(question, result, source)
    return result


if __name__ == "__main__":
    result = answer("How do I add a correlation ID to my logs?")
    print(result["answer"])
    print("\nSources:")
    for n, hit in enumerate(result["hits"], start=1):
        print(f"[{n}] {hit['source']} — {hit['section']} (score {hit['score']:.3f})")
    print(
        f"\nstop_reason={result['stop_reason']}  tokens in/out: {result['input_tokens']}/{result['output_tokens']}"
    )
    print(f"cost: ${result['cost_usd']:.6f}  latency (ms): {result['latency_ms']}")
