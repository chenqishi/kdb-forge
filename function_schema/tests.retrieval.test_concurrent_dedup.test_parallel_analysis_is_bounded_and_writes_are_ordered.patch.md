# tests.retrieval.test_concurrent_dedup.test_parallel_analysis_is_bounded_and_writes_are_ordered.patch

## Signature

`test_parallel_analysis_is_bounded_and_writes_are_ordered.patch(expected, fields)`

## Inputs / Outputs

断言业务写入只发生在主线程，透传内存store.patch。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
