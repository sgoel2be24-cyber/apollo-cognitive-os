# Phase 2 Retrieval Evaluation

The frozen public corpus contains 20 questions over the synthetic fixture vault. One evaluator runs
lexical, semantic, and hybrid retrieval against the same questions at `k=5`, measuring hit rate,
recall, mean reciprocal rank, citation correctness, path correctness, repeatability, mean latency,
and p95 latency. Repeated retrieval is compared exactly; timings are observational, not a CI gate.

Selected-model results on 2026-07-11:

| Mode | Hit@5 | Recall@5 | MRR | Citation | Path | Repeatability |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lexical | 1.000 | 0.975 | 0.935 | 0.900 | 1.000 | 1.000 |
| Semantic | 0.900 | 0.875 | 0.660 | 0.900 | 0.900 | 1.000 |
| Hybrid | 1.000 | 0.975 | 0.925 | 0.950 | 1.000 | 1.000 |

Hybrid retains lexical hit rate and recall while improving citation correctness by five percentage
points. Semantic-only retrieval supplies complementary candidates but is not treated as a universal
replacement for lexical retrieval. Private questions, results, vectors, and note text stay ignored.
