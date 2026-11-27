# kdb.retrieval.ingestion.conflict_jobs.selection_matches

## Signature

`selection_matches(selected, fresh)`

## Inputs / Outputs

比较实时知识与选取快照：未删除、fingerprint、审核、快照存在的质量与来源字段必须一致。纯判定，不写入。

## SQL / ES

无SQL；仅现有store及模型边界。分析不执行删除、修改或标记写入。

## Source

`src/kdb/retrieval/ingestion/conflict_jobs.py`
