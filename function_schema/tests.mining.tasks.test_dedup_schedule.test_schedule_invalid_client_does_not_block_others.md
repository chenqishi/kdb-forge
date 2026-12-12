# tests.mining.tasks.test_dedup_schedule.test_schedule_invalid_client_does_not_block_others

## Inputs / Outputs

验证单客户参数错误隔离与显式client限制。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

