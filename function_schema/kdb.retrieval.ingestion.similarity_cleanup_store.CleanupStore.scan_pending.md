# kdb.retrieval.ingestion.similarity_cleanup_store.CleanupStore.scan_pending

## Inputs / Outputs

helpers.scan按audit_result=-1、del_flag=0、类型及可选quality_level滚动读取，返回source与CAS版本；没有exists(similarity_info)查询，源字段不索引。游标失败上抛，最终关闭scroll。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
