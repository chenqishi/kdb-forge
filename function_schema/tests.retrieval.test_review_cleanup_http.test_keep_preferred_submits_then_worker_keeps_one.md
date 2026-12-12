# tests.retrieval.test_review_cleanup_http.test_keep_preferred_submits_then_worker_keeps_one

## Inputs / Outputs

通过检索 HTTP、任务 HTTP、原队列和任务执行器验证先返回回执、后按单向关系保留一条，另一条软删除并保留原审核状态。覆盖默认质量和显式不限质量。

## SQL / ES

SQL 和 ES 使用离线替身。

## Source

`tests/retrieval/test_review_cleanup_http.py`
