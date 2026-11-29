# kdb.retrieval.ingestion.similarity_cleanup_store.CleanupStore.scan_pending

## Inputs / Outputs

helpers.scan按audit_result=-1、del_flag=0、类型及可选quality_level滚动读取，返回字段投影与 CAS 版本。fields 默认取任务所需字段，同步审核只选审核状态及关系字段；没有exists(similarity_info)查询，源字段不索引。可选 chatqa_task_id 进一步限定 chat_auto 和精确任务 ID，兼容 keyword 与 text.keyword 的映射，读取后核对来源。游标失败上抛，最终关闭scroll。

## SQL / ES

只读 ES8 指定索引和知识类型。审核、软删等写入由各自的批量方法负责。无 SQL。
