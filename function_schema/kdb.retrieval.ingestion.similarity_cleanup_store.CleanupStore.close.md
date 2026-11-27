# kdb.retrieval.ingestion.similarity_cleanup_store.CleanupStore.close

## Inputs / Outputs

关闭持有引擎连接，不改变业务数据。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
