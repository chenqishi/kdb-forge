# kdb.retrieval.ingestion.conflict_jobs.DedupJob._analyze_isolated

## Signature

`DedupJob._analyze_isolated(self, record)`

## Inputs / Outputs

读取并验证选取快照；对本次分析复制ModelGateway并创建独立usage，调用相同analyze流程。返回(result或Exception或None, usage)，None表示该快照已失效、主线程复核后跳过。只读ES与模型，无业务写入。

## SQL / ES

无SQL；仅现有store及模型边界。分析不执行删除、修改或标记写入。

## Source

`src/kdb/retrieval/ingestion/conflict_jobs.py`
