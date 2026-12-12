# tests.mining.tasks.test_dedup_schedule.test_monitor_timeout_does_not_stop_task

## Inputs / Outputs

验证监控超时不调用停止/修改接口。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

