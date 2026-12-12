# tests.retrieval.test_similarity_cleanup.test_order_independence_and_every_deletion_has_final_direct_survivor

## Inputs / Outputs
离线测试隔离fixture/请求。验证关系范围、直接保留、CAS软删、失败对账或任务接口及状态契约；无外部网络/生产写入。

## SQL / ES
使用内存ES及SQL替身，真实验收单独在临时索引执行。
