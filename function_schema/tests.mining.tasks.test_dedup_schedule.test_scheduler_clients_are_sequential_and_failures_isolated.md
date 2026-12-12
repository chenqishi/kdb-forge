# tests.mining.tasks.test_dedup_schedule.test_scheduler_clients_are_sequential_and_failures_isolated

## Inputs / Outputs

验证按客户串行提交/等待，确定失败不会阻止下一客户。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

