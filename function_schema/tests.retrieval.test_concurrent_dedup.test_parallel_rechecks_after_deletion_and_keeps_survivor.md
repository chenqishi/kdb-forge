# tests.retrieval.test_concurrent_dedup.test_parallel_rechecks_after_deletion_and_keeps_survivor

## Signature

`test_parallel_rechecks_after_deletion_and_keeps_survivor(policy)`

## Inputs / Outputs

并发预计算后前条软删使本窗口后条重算；验证保留者存活、过期候选不再参与结果，keep_old/keep_new均安全。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
