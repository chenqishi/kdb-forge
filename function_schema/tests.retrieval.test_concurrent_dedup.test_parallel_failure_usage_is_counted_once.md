# tests.retrieval.test_concurrent_dedup.test_parallel_failure_usage_is_counted_once

## Signature

`test_parallel_failure_usage_is_counted_once()`

## Inputs / Outputs

一个分析失败时另一分析仍完成，失败请求计入usage，不标different且不重复计算无关条目。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
