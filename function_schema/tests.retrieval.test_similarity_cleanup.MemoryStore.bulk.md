# tests.retrieval.test_similarity_cleanup.MemoryStore.bulk

## Inputs / Outputs
逐条处理版本前置条件，回执含实际 _index 与 _id。验证关系范围、直接保留、CAS软删、失败对账或任务接口及状态契约；无外部网络/生产写入。

## SQL / ES
使用内存ES及SQL替身，真实验收单独在临时索引执行。
