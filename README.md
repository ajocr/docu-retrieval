# Powertools Docs Q&A: a measured RAG system

Ask a question about [Powertools for AWS Lambda (Python)](https://docs.powertools.aws.dev/lambda/python/latest/) and get a short answer that cites the exact documentation passages it came from, or a plain "I don't know" when the docs don't cover it.

**Live demo:** _coming soon (Streamlit Community Cloud)_

The goal of this project is not just a working chatbot but a system with numbers behind it: every query is logged with its retrieval scores, token cost and latency, and retrieval and answers are scored against a hand-reviewed eval set.

## Results so far

Measured on a 20-question eval set (15 answerable, 4 out of scope, 1 whose answer is only in an unindexed code sample).

| Metric | Result |
|---|---|
| SourceHitRate@3 (right file in top 3) | 16/16 = 100% |
| Hit@1 (right file ranked first) | 12/16 = 75% |
| MRR | 0.875 |
| Out-of-scope questions refused | 4/4 |
| Answerable questions refused | 2/15 (both retrieval misses, see below) |
| Cost per query | ~$0.00025 (Claude Haiku 5.5) |
| Latency | p50 1.7 s, max 4.0 s (retrieval median ~120 ms, the rest is the LLM) |

**What the 100% hides.** File-level hit rate is a ceiling here. Reading the retrieved chunks showed that in 3 of 16 cases the right *file* was retrieved but not the *section* that answers the question. In two of those, Claude correctly answered "I don't know" because the passage it needed was never in its context. Those two "false refusals" are retrieval failures, not model failures: the model followed its grounding rules. A stricter context metric is the next eval change.

_Manual answer-quality grading and a before/after chunking experiment are in progress._

## How it works

```mermaid
flowchart LR
    A["Powertools docs<br/>54 markdown files"] --> B["ingest.py<br/>split by heading,<br/>pack to 200 words,<br/>skip boilerplate"]
    B --> C["chunks.jsonl<br/>1,022 chunks"]
    C --> D["index.py<br/>all-MiniLM-L6-v2"]
    D --> E[("ChromaDB<br/>cosine")]
    Q["Question"] --> F["search.py<br/>top 3 chunks"]
    E --> F
    F --> G["answer.py<br/>numbered context<br/>+ grounding rules"]
    G --> H["Claude Haiku 5.5"]
    H --> I["Answer with [n] citations"]
    G --> L["logs/interactions.jsonl"]
```

1. **Ingest** (`rag/ingest.py`): loads markdown, splits it into sections at headings, and packs long sections into chunks of whole paragraphs up to 200 words. Sections that are only build-time directives (`:::` API stubs, `--8<--` code includes, content-tab markers) are skipped.
2. **Index** (`rag/index.py`): embeds every chunk with all-MiniLM-L6-v2 (Chroma's built-in ONNX version, no PyTorch) and stores it in ChromaDB with cosine distance. Each run rebuilds the collection from scratch, so the index always matches `chunks.jsonl`.
3. **Retrieve** (`rag/search.py`): embeds the question with the same model and returns the top 3 chunks with their source file, section and cosine similarity.
4. **Answer** (`rag/answer.py`): numbers the chunks `[1] [2] [3]` and sends them to Claude Haiku 5.5 with five rules: answer only from the passages, cite every claim, answer partially when the docs only partly cover it, reply exactly "I don't know based on the Powertools docs." when they don't cover it at all, and keep it under 150 words of plain text.
5. **Log** : every call appends one JSON line with the question, retrieved IDs and scores, answer, tokens, cost in USD, and latency split into retrieval and LLM time.
6. **UI** (`rag/app.py`): a Streamlit page with the answer, the cited sources and their scores, and an expandable view of the exact text the model was given.

## Design decisions

- **Header-based chunking with a size cap.** Doc headings already mark topic boundaries, so splitting on them keeps each chunk about one thing. The 200-word cap exists because all-MiniLM-L6-v2 stops reading at 256 tokens; anything longer would be silently truncated before embedding.
- **A small local embedding model.** MiniLM runs on CPU in milliseconds and costs nothing per query, which keeps retrieval around 120 ms. Its limits show up in the eval (see "What broke") and are the first thing to revisit.
- **Haiku 5.5 for generation.** The task is short, grounded answers over three passages, so a small model at low effort is enough and costs about a fortieth of a cent per question. A Haiku vs Opus comparison on the same eval set is planned to check that assumption.
- **The model, not a score threshold, decides when to refuse.** Out-of-scope questions retrieved chunks with similarity as high as 0.75, while one answerable question's best match scored 0.40. No similarity cutoff separates them, so refusal is handled by the prompt's grounding rules and checked in the eval.
- **File-level eval labels.** Questions are labelled with the file(s) that answer them, not chunk IDs, so the labels stay valid when chunking changes. The trade-off is that a hit on the right file can still miss the right section (see results above).
- **Eval questions** were drafted with Claude from the docs, then reviewed and approved by hand. Several in-scope questions are deliberately paraphrased (for example "redact" instead of the docs' "erase") to test retrieval when the user doesn't know the docs' vocabulary.

## What broke, and what I did about it

| Problem | Cause | What I did |
|---|---|---|
| Empty chunks from the API reference pages | `api_doc/` pages are only `::: module.path` directives that the docs site expands at build time | Skip any section whose lines are all directives, including the indented options under `:::`. Logged as skipped. |
| Code samples missing from the index | Examples are pulled in at build time with `--8<--` includes, so the markdown only contains the include line | Not fixed yet (known limitation). The prompt's partial-answer rule makes Claude say when a code example exists but isn't shown, instead of inventing one. The eval includes a question that tests this. |
| 16 boilerplate chunks still indexed after the fix above | Include-only sections wrapped in content tabs (`=== "SAM example"`) weren't recognised, and the check ran per section, so a section with some prose could still produce a chunk that was only an include | Added `===` to the boilerplate markers and also check each chunk after splitting. 1,038 chunks became 1,022. |
| Each click in the UI called Claude again | Streamlit reruns the whole script on every interaction, including opening an expander | Moved the question into a form and kept the result in `st.session_state`, so Claude is called once per submitted question. Verified in the logs. |
| Right file retrieved, wrong section | Mermaid diagrams repeat words like "Lambda" and "Logger" and outscore the real answer; one key section is mostly HTML layout markup and embeds poorly | Found by reading eval results, not by the headline metric. Next steps: strip diagram and layout markup before embedding, and score retrieval on content, not just file. |

## Known limitations

- Code samples are not indexed (see above), so "show me the code" questions get partial answers.
- Retrieval always returns 3 chunks, even when nothing relevant exists; the LLM's refusal rule is the only guard.
- Failed API calls are not logged.
- On Streamlit Community Cloud, the log file is lost when the app restarts. Eval results are generated locally and committed.
- The eval set is 20 questions: enough to find failure modes, too small for fine-grained comparisons.

## Run it locally

Tested with Python 3.12. You need an Anthropic API key.

```bash
git clone https://github.com/ajocr/docu-retrieval.git
cd docu-retrieval
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Create a file named `.env` in the project root containing one line:

```
ANTHROPIC_API_KEY=your-key-here
```

Then, from `rag/`:

```bash
cd rag
python ingest.py                  # optional: chunks.jsonl is already committed
python index.py                   # builds rag/chroma_db/ (downloads the embedding model on first run)
streamlit run app.py              # opens http://localhost:8501
```

Run the eval:

```bash
python eval/run_eval.py --retrieval-only   # retrieval metrics only, no API calls
python eval/run_eval.py                    # full run with Claude, about half a cent
```

Results are written to `rag/eval/results/`.

## Example questions

- How do I add a correlation ID to my logs?
- When processing an SQS batch, how do I make sure only the failed messages get retried?
- How long does the Parameters utility cache values by default, and how do I change it?
- After the circuit breaker opens, how does it decide to start sending traffic again?
- How do I deploy a Django app on Heroku? _(should answer "I don't know")_

## Project structure

```
rag/
  ingest.py         markdown → chunks.jsonl
  index.py          chunks.jsonl → ChromaDB
  search.py         top-k semantic search
  answer.py         prompt, Claude call, cost/latency, logging
  app.py            Streamlit UI
  docs/             the Powertools markdown docs (source corpus)
  eval/
    questions.jsonl the 20-question eval set
    run_eval.py     scoring script
    results/        one JSONL file per eval run
```

## Next steps

- Section- or fact-level retrieval scoring, so "right file, wrong section" is measured instead of found by hand
- Chunking experiment (strip diagram markup, overlap) measured with Hit@1 and MRR
- Haiku 5.5 vs Opus 5.5 on the eval set: quality, refusals, cost, latency
- FastAPI endpoint and Dockerfile

## Acknowledgements

The source documents are the public docs of [Powertools for AWS Lambda (Python)](https://github.com/aws-powertools/powertools-lambda-python), used here as a retrieval corpus.
