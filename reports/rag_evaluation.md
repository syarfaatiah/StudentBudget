# RAG retrieval evaluation

Corpus: 795 passages (curated student FAQ, aid guide, Kaggle Banking FAQ, data/knowledge/*.md). Gold set: 30 hand-written queries (15 English, 15 Malay). The RAG step passes the top 4 passages to the LLM, so R@4 is the key number.

| Retriever | R@1 | R@3 | R@4 | EN R@4 | BM R@4 | ms/query |
|---|---|---|---|---|---|---|
| TF-IDF word + char (sparse) | 0.63 | 0.90 | 0.93 | 0.87 | 1.00 | 4.1 |
| Dense: all-MiniLM-L6-v2 | 0.43 | 0.73 | 0.77 | 1.00 | 0.53 | 18.6 |
| Dense: paraphrase-multilingual-MiniLM-L12-v2 | 0.47 | 0.73 | 0.80 | 0.93 | 0.67 | 30.2 |
| Hybrid: paraphrase-multilingual-MiniLM-L12-v2 + TF-IDF (w=0.6) | 0.77 | 0.90 | 0.93 | 0.93 | 0.93 | 34.7 |

**Honest limits**

* The 30 queries were written by the team, not collected from real users.
* The curated-source boost (1.2) and hybrid weight (0.6) were set while looking at this set, so these are indicative numbers, not a held-out result.
* Retrieval only. Generated answers are additionally checked by code: every answer must cite a retrieved passage, and any number not found in the passages makes the answer rejected (tests/test_rag.py).
* 'not run' = the Sentence Transformers model could not be loaded (install requirements-optional.txt and run once with internet).
