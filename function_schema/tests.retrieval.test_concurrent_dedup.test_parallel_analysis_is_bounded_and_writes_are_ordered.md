# tests.retrieval.test_concurrent_dedup.test_parallel_analysis_is_bounded_and_writes_are_ordered

## Signature

`test_parallel_analysis_is_bounded_and_writes_are_ordered(monkeypatch)`

## Inputs / Outputs

四条记录两条并发；验证最多两条在途、写入及sink始终主线程按输入顺序、Token统计准确。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
