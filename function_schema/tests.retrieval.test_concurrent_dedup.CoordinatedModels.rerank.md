# tests.retrieval.test_concurrent_dedup.CoordinatedModels.rerank

## Signature

`CoordinatedModels.rerank(self, current, rows)`

## Inputs / Outputs

使用线程屏障记录最大同时执行数，模拟有限I/O等待及可注入失败，并计入重排usage。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
