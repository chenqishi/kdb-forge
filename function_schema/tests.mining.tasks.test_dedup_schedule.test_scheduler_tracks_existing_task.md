# tests.mining.tasks.test_dedup_schedule.test_scheduler_tracks_existing_task

## Inputs / Outputs

验证已有任务直接监控，不另发POST。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

