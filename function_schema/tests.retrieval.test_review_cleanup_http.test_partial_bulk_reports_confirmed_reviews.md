# tests.retrieval.test_review_cleanup_http.test_partial_bulk_reports_confirmed_reviews

## Inputs / Outputs

同一批次中分别模拟并发冲突及失败，检查返回的软删除数、各类异常数以及知识的审核和删除状态。

## SQL / ES

SQL 和 ES 使用离线替身。

## Source

`tests/retrieval/test_review_cleanup_http.py`
