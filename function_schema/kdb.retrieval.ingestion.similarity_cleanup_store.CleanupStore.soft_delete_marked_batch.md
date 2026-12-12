# kdb.retrieval.ingestion.similarity_cleanup_store.CleanupStore.soft_delete_marked_batch

## Inputs

接收一个有版本号的已选待审记录批次，索引限定为当前 store。

## Outputs

按 ES 逐项回执统计已软删除、并发跳过及失败。响应不完整或传输失败时，上层报告未确认数。

## SQL / ES

单次 ES bulk 更新，写入 `del_flag=1` 和 `del_reason=similarity_cleanup:reject_marked`。保留原审核状态，使用 if_seq_no 和 if_primary_term。无 SQL。

## Source

`src/kdb/retrieval/ingestion/similarity_cleanup_store.py`
