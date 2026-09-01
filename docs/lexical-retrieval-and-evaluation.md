# Lexical Retrieval, Ranking, and Evaluation

SQLite FTS5 indexes note title/path/aliases/tags, heading documents, and body blocks. Queries in
quotes remain exact phrases. Unquoted queries are tokenized deterministically, common question
words are removed, and remaining terms are joined with OR. There is no model-based expansion.

BM25 uses higher weights for title, alias, heading, and tag columns than body and path. Because
SQLite returns lower BM25 values for stronger matches, results sort ascending by score, then by
case-insensitive normalized path and stable document ID. Path filtering uses escaped SQL `LIKE`.

Each result includes identity, title, excerpt, detected matched field, raw lexical score,
metadata, and an exact note/heading/block citation.

The frozen 20-question public corpus measures Hit@K, Recall@K, MRR, citation correctness, path
correctness, repeated-query equality, mean latency, and p95 latency. Relevance is based on
human-authored expected paths/headings/blocks, not generated answers.

Measured Phase 1 K=5 results are recorded in the verification report. Lexical retrieval remains
limited by vocabulary mismatch, morphology, synonyms, and questions whose correct behavior is
abstention. Semantic retrieval remains prohibited until a later approved phase.
