# kdb.retrieval.ingestion.similarity_cleanup_store.CleanupStore.apply_batch

## Inputs / Outputs

先实时核对删除项和保留项的CAS版本及内容指纹；失效跳过。写JSONL删除前字段快照并fsync后批量CAS软删，保留正文、审核和相似字段；逐项计数，响应不确定时实时读标记核对；不盲重发。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
