# tests.retrieval.test_chatqa_cleanup.test_failed_batch_defers_all_deletes_and_retries_only_open_checks

## Inputs

离线测试的内存数据或 pytest fixtures。

## Outputs

验证判定失败时阻止整批删除，重试只重新判定未完成的记录。

## SQL / ES

无线上 SQL 或 ES 操作。
