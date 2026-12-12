# kdb.mining.bridges.retrieval.estimate_dedup_tokens

## Signature

`estimate_dedup_tokens(record, candidate_count=60, llm_config=None)`

## Inputs

待处理知识与候选上限。

## Outputs

桥接检索域estimate_tokens；不调用模型、不读写SQL/ES。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/bridges/retrieval.py`


## Candidate batching update

经检索桥传递文本、候选数和有效批量配置给estimate_tokens，不调用模型。
