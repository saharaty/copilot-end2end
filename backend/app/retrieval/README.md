# Retrieval

The retrieval layer searches `document_chunks` using semantic similarity and
PostgreSQL full-text search, combines both ranked lists with Reciprocal Rank
Fusion (RRF), then attaches nearby chunks for context.

## Defaults

| Setting | Default | Purpose |
| --- | ---: | --- |
| `retrieval_candidate_limit` | `30` | Maximum candidates returned by each search method before fusion. |
| `retrieval_result_limit` | `10` | Maximum fused passages returned. |
| `retrieval_rrf_k` | `60` | RRF constant used to combine ranks; each rank contributes `1 / (k + rank)`. |
| `retrieval_neighbor_count` | `1` | Number of chunks on each side of a result to attach. Set to `0` to disable neighbors. |
| `google_embedding_model` | `gemini-embedding-2` | Gemini model used for query and corpus vectors. |
| `google_chat_model` | `gemini-2.5-flash` | Gemini model used for keyword extraction and grounded answers. |
| `google_embedding_dimensions` | `1536` | Required length of the query vector and database column. |

These settings are defined in `app/config.py` and can be overridden through the
backend settings environment. Search methods also accept per-call limits.

## Pipeline

Call `retrieve_passages(session, query_text, query_embedding)` with an open
SQLAlchemy session, the user's text query, and its embedding vector. Retrieval
does not generate query embeddings itself; the assistant's `search_filings`
tool embeds the query first.

```mermaid
flowchart TD
    A[Query text and 1536-dimension embedding] --> B[Semantic search]
    A --> C[PostgreSQL full-text search]
    B --> D[Up to 30 semantic candidates]
    C --> E[Up to 30 lexical candidates]
    D --> F[Reciprocal Rank Fusion]
    E --> F
    F --> G[Top 10 fused passages]
    G --> H[Attach adjacent chunks]
    H --> I[Ranked passages with filing metadata]
```

Semantic search orders chunks by pgvector cosine distance and skips rows without
embeddings. Full-text search uses English `websearch_to_tsquery` and
`ts_rank_cd`. RRF combines ranks by chunk ID; a passage found by both searches
receives contributions from both. Results include source filing metadata and,
by default, the immediately preceding and following chunks from the same
document when available.

The defaults are configurable with `RETRIEVAL_CANDIDATE_LIMIT`,
`RETRIEVAL_RESULT_LIMIT`, `RETRIEVAL_RRF_K`, `RETRIEVAL_NEIGHBOR_COUNT`,
`GOOGLE_EMBEDDING_MODEL`, and `GOOGLE_EMBEDDING_DIMENSIONS`. The assistant
model can be overridden with `GOOGLE_CHAT_MODEL`, for example
`gemini-2.5-flash-lite`.
