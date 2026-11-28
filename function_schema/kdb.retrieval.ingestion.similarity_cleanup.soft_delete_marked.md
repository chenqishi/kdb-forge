# kdb.retrieval.ingestion.similarity_cleanup.soft_delete_marked

## Inputs

同一索引、知识类型、可选质量与已有关系，支持 dry_run 和分批。

## Outputs

按当前记录保存的有效关系选取待审项，使用扫描时的 ES 版本批量软删除。返回扫描、命中、已软删除、跳过、失败与未确认数。预览只统计命中。

## SQL / ES

ES 分页读取待审知识，复用 CleanupStore 批量更新并在写入后一次刷新。无 SQL。

## Source

`src/kdb/retrieval/ingestion/similarity_cleanup.py`
