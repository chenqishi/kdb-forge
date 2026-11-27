# tests.mining.tasks.test_dedup_schedule.test_restart_respects_active_scope

## Inputs / Outputs

验证重启不会绕过已有排队或运行的去重任务。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

