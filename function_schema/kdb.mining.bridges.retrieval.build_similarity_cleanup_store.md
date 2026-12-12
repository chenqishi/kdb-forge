# kdb.mining.bridges.retrieval.build_similarity_cleanup_store

## Inputs / Outputs

检索桥唯一构造CleanupStore边界；供任务控制器调用，不引入反向依赖。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
