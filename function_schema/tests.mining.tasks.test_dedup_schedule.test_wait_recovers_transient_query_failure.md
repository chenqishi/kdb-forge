# tests.mining.tasks.test_dedup_schedule.test_wait_recovers_transient_query_failure

## Inputs / Outputs

验证短暂查询失败后继续轮询至完成。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

