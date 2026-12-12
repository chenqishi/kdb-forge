# kdb.retrieval.ingestion.similarity_cleanup_store.CleanupStore.__init__

## Inputs / Outputs

持有统一ES8路由引擎及单一index，维护接口只取必要字段，不构造模型。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
