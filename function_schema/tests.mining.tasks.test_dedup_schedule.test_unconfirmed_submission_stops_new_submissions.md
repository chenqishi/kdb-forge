# tests.mining.tasks.test_dedup_schedule.test_unconfirmed_submission_stops_new_submissions

## Inputs / Outputs

验证无法确认提交结果时停止本轮新增提交并显式报错。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

