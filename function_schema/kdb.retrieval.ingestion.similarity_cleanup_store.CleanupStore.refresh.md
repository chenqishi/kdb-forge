# kdb.retrieval.ingestion.similarity_cleanup_store.CleanupStore.refresh

## Inputs / Outputs

每批结束刷新当前index，未获完整分片确认则失败；不用wait_for。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
