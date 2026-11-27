# kdb.retrieval.ingestion.similarity_cleanup.retention_rank

## Inputs / Outputs

已审核通过1/2优先；其次按带时区的入库时间从新到旧，ID稳定破同分。待审缺少有效时间则跳过；已审核缺失时间按最早处理。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
