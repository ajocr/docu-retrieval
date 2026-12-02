# Project plan and progress

## Step 1: Choose a domain and build the ingestion pipeline
- [x] Select a document collection of 30-75 markdown, text, or HTML files from a real open-source project or public docs.
  - Powertools for AWS Lambda (Python) docs: 54 files contribute chunks, after site-build files and `includes/` are excluded and `:::` / `--8<--` stubs are skipped.
- [x] Write an ingestion script that loads files, extracts plain text, preserves metadata (source, section, chunk index), and skips empty content.
- [x] Choose a chunking strategy (header-based splitting with fixed-size fallback) and document average chunk size and total chunk count.
  - Header-based sections; sections over 200 words are packed by paragraph (no overlap). 1,022 chunks, average 84 words, max 200. Boilerplate skipped per section and per piece (was 1,038 before `===` tab lines and per-piece checks were added).

## Step 2: Generate embeddings and index in ChromaDB
- [x] Use the all-MiniLM-L6-v2 sentence-transformer model to generate embeddings for each chunk.
- [x] Index chunks in ChromaDB with their text, embeddings, metadata, and unique chunk IDs.
- [x] Confirm the index supports a full re-run from scratch and verify retrieval with a test query.

## Step 3: Build the RAG answer generation pipeline
- [x] Implement a semantic search function that retrieves the top 3 chunks for a user question.
- [x] Build a RAG prompt instructing the LLM to answer using only retrieved context and cite sources with bracketed labels.
- [x] Create the Streamlit interface with a question input, generated answer, source list, and expandable retrieved context.

## Step 4: Add logging and evaluate the system
- [x] Log each interaction to a JSONL file: timestamp, question, retrieved source IDs, scores, and the generated answer.
  - [x] Also log latency and token cost (input/output tokens) per query.
- [ ] Create an evaluation dataset of 15-20 questions and measure SourceHitRate@3 across the test set.
  - [ ] Include 3-5 out-of-scope questions the docs can't answer; check the app says "I don't know" and doesn't invent an answer.
- [ ] Manually review answer quality and classify results as Accurate, Partially Accurate, Incorrect, or Not Answerable.
- [ ] Run one before/after chunking experiment (e.g. no overlap vs overlap) and report both SourceHitRate@3 values. "No difference" is a valid finding.

## Step 5: Deploy and document
- [ ] Deploy the app to Streamlit Community Cloud or Hugging Face Spaces.
- [ ] Write EVALUATION.md: dataset details, SourceHitRate@3, answer quality results, improvement ideas.
- [ ] Write a README: live demo link, architecture overview, setup instructions, example questions, and known limitations.
  - [ ] Add a "What broke" section: empty `api_doc/` chunks (`:::` stubs), code samples missing behind `--8<--` includes, and what was done about each.

## Stretch goals (only after the five steps)
Ordered for AI engineer roles first; each still helps for solutions/AI ops roles.
- [ ] FastAPI endpoint and Dockerfile.
- [ ] Compare Haiku 5.5 vs Opus 5.5 on the eval set: answer quality, refusal accuracy, cost and latency per query.
- [ ] Lightweight graph-expanded retrieval from markdown links, compared against baseline SourceHitRate@3.
- [ ] Make the docs folder a setting so the pipeline runs on any corpus.
- [x] Use Claude as the generation model. (Done in Step 3: Claude Haiku 5.5.)

## Current status
- Step 1 done: `chunks.jsonl` has 1,022 chunks from 54 files (average 84 words). Originally 1,038; 16 include-only chunks got through because `=== "tab"` lines weren't boilerplate prefixes and the check ran per section, not per piece. Fixed both ("What broke" item).
- Step 2 done: 1,022 chunks indexed (originally 1,038) in `rag/chroma_db/` (cosine, built-in MiniLM embedder) in ~9s.
- Test query "How do I add a correlation ID to my logs?" returned 3 core/logger.md correlation-ID chunks (distance 0.38-0.45).
- Step 3: `search(question, k=3)` in rag/search.py returns id, source, section, text, score (cosine similarity).
- LLM chosen: Claude Haiku 5.5. Prompt design chosen: numbered [1] [2] [3] labels, exact "I don't know based on the Powertools docs." refusal (see CLAUDE.md). anthropic + python-dotenv installed; key loads from .env.
- rag/answer.py: SYSTEM_PROMPT (Option B: 5 rules, no outside knowledge, partial answers allowed, <150 words) + build_context(hits). answer(question) calls Haiku 5.5 at effort low, returns answer, hits, stop_reason, input/output tokens.
- Test question answered with correct [1]-[3] citations; said code examples aren't shown (the --8<-- limitation). ~1,140 in / 158 out tokens, ~$0.0002.
- Step 3 done: rag/app.py (Streamlit) shows answer, sources with scores, and expandable chunk text. Run from rag/: `streamlit run app.py`.
- Streamlit rerun fix: st.form + st.session_state, so Claude is called once per submitted question (expanders just redraw).
- Logging: answer() appends to rag/logs/interactions.jsonl (git-ignored). Fields: timestamp (UTC), source (cli/app/eval), question, model, retrieved_ids, scores, answer, stop_reason, input/output tokens, cost_usd, latency_ms {retrieval, llm, total}.
- First 3 logged queries: retrieval 143-190 ms, LLM 1.3-4.2 s, ~$0.0002-0.0003 per query.
- Known limitations (for README): failed API calls are not logged (decided not needed); Streamlit Cloud doesn't persist files, so deployed logs are lost on restart.
- Eval set: rag/eval/questions.jsonl, 20 questions: 15 in_scope, 4 out_of_scope, 1 not_indexed (o05, SAM template behind --8<--). Hits are file-level (expected_sources), so labels survive chunking changes. Drafted by Claude from the docs, reviewed and approved by me.
- rag/eval/run_eval.py: `--retrieval-only` (free, search only) or full (answer() + Claude). Writes rag/eval/results/<timestamp>-<mode>.jsonl (committed).
- Baseline retrieval (1,022 chunks, header + 200-word packing, no overlap): SourceHitRate@3 16/16 = 100%, Hit@1 12/16 = 75%, MRR 0.875. Rank-2 hits: q04, q07, q14, q15. 100% @3 is a ceiling, so use Hit@1/MRR for the chunking experiment.
- Findings for EVALUATION.md: q07 is a lucky file-level hit (got "Testing your code", missed "Required resources", which is mostly HTML grid markup); out-of-scope top scores (o03 0.747, o02 0.641) overlap in-scope ones (q12 0.395), so a score threshold cannot replace the LLM refusal; reranker is an improvement idea.
- Next: full eval run (`python eval/run_eval.py`, ~$0.005), check refusals, then grade answers by hand.