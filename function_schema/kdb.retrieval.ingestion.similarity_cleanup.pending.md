# kdb.retrieval.ingestion.similarity_cleanup.pending

## Inputs / Outputs

判断同类型、del_flag=0、audit_result=-1且质量符合指定条件；不限制来源。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
