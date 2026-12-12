# kdb.retrieval.ingestion.similarity_cleanup.compact

## Inputs / Outputs

保存选择与CAS所需元数据、内容指纹和允许关系，不保留向量及大正文。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
