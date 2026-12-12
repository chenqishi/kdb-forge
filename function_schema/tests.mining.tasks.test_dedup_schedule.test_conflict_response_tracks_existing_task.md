# tests.mining.tasks.test_dedup_schedule.test_conflict_response_tracks_existing_task

## Inputs / Outputs

验证服务409返回已有task_id后继续跟踪。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

