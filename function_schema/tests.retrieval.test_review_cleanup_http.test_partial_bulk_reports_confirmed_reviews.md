# tests.retrieval.test_review_cleanup_http.test_partial_bulk_reports_confirmed_reviews

## Inputs / Outputs

同一批次中分别模拟并发冲突及失败，检查返回的逐类计数和真实写入。

## SQL / ES

SQL 和 ES 使用离线替身。

## Source

`tests/retrieval/test_review_cleanup_http.py`
