# tests.mining.tasks.test_dedup_schedule.test_wait_requires_both_completion_statuses

## Inputs / Outputs

验证任务外层状态与task_result一致才算成功。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

