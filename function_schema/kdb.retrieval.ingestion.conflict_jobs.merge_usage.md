# kdb.retrieval.ingestion.conflict_jobs.merge_usage

## Signature

`merge_usage(total, incremental)`

## Inputs / Outputs

主线程累加每个独立分析产生的rerank/LLM请求数、重试数与token计数；失败及被废弃的预计算也计入，工作线程不修改共享usage。

## SQL / ES

无SQL；仅现有store及模型边界。分析不执行删除、修改或标记写入。

## Source

`src/kdb/retrieval/ingestion/conflict_jobs.py`
