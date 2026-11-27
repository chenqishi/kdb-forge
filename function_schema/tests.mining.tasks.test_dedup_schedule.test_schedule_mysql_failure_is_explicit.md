# tests.mining.tasks.test_dedup_schedule.test_schedule_mysql_failure_is_explicit

## Inputs / Outputs

验证MySQL不可用不会当成空配置成功。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

