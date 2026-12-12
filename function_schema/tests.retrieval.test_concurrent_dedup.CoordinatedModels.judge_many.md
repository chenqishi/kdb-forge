# tests.retrieval.test_concurrent_dedup.CoordinatedModels.judge_many

## Signature

`CoordinatedModels.judge_many(self, current, rows)`

## Inputs / Outputs

按本条请求计入LLM用量，返回确定关系，可模拟分析期间外部审核变更。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
