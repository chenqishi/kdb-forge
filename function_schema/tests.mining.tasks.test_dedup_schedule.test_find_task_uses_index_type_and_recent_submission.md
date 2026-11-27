# tests.mining.tasks.test_dedup_schedule.test_find_task_uses_index_type_and_recent_submission

## Inputs / Outputs

验证同index同类型匹配、活动状态与提交时间核对。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

