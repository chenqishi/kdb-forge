# tests.retrieval.test_concurrent_dedup.test_parallel_sink_failure_drains_usage

## Signature

`test_parallel_sink_failure_drains_usage()`

## Inputs / Outputs

sink失败向调用方传播，关闭窗口时仍收齐已启动分析的实际用量，不写知识。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
