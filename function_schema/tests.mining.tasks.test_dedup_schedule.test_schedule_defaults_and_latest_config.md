# tests.mining.tasks.test_dedup_schedule.test_schedule_defaults_and_latest_config

## Inputs / Outputs

验证两客户默认参数、最新配置覆盖、关闭开关及SQL过滤范围。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

