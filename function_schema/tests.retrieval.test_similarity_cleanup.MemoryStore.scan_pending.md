# tests.retrieval.test_similarity_cleanup.MemoryStore.scan_pending

## Inputs / Outputs
生成器在开始扫描时复制快照，支持字段投影并保留 ES 版本元数据。验证关系范围、直接保留、CAS软删、失败对账或任务接口及状态契约；无外部网络/生产写入。

## SQL / ES
使用内存ES及SQL替身，真实验收单独在临时索引执行。
