# tests.retrieval.test_concurrent_dedup.test_invalid_record_concurrency

## Signature

`test_invalid_record_concurrency(value)`

## Inputs / Outputs

非1..4整数并发值在读取知识或启动线程之前被拒绝。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
