# kdb.retrieval.ingestion.similarity_cleanup_store.CleanupStore.reject_batch

## Inputs

接收一个有版本号的已选待审记录批次，索引限定为当前 store。

## Outputs

按 ES 实际逐项回执统计驳回、并发跳过及失败；响应不完整或传输失败上抛供调用方报告未确认数。

## SQL / ES

单次 ES bulk，仅写 audit_result=0，使用 if_seq_no 和 if_primary_term。无 SQL。

## Source

`src/kdb/retrieval/ingestion/similarity_cleanup_store.py`
