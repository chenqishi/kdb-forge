# tests.mining.tasks.test_dedup_schedule.test_admission_serializes_manual_submissions

## Inputs / Outputs

两个真实Flask测试请求并发提交，断言同范围仅插入/入队一次，另一请求409。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

