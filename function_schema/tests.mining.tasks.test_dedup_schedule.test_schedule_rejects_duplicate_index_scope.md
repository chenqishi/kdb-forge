# tests.mining.tasks.test_dedup_schedule.test_schedule_rejects_duplicate_index_scope

## Inputs / Outputs

验证不同client映射同index同类型时不重复启动。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

