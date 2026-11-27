# tests.mining.tasks.test_dedup_schedule.test_submission_timeout_reconciles_without_second_post

## Inputs / Outputs

验证提交响应丢失后从SQL恢复task_id，含已完成任务。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

