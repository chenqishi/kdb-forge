# kdb.mining.bridges.retrieval.apply_similarity_cleanup

## Inputs / Outputs

任务控制器调用检索域固定计划执行，保留原模型判定关系。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
