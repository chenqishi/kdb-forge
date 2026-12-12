# kdb.retrieval.ingestion.similarity_cleanup_store.CleanupStore.read_many

## Inputs / Outputs

按batch_size实时mget，同index返回source及CAS版本；not-found省略，其他逐项错误明确失败。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
