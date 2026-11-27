# kdb.retrieval.ingestion.similarity_cleanup.reject_marked

## Inputs

同一索引、知识类型、可选质量与已有关系，支持 dry_run 和分批。

## Outputs

只按当前记录自己保存的有效关系选择待审项，按页校验版本并驳回；返回扫描、命中、驳回、跳过、失败与未确认数。

## SQL / ES

ES 分页读取待审知识，复用 CleanupStore 批量更新并在写入后一次刷新。无 SQL。

## Source

`src/kdb/retrieval/ingestion/similarity_cleanup.py`
