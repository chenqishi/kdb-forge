# tests.mining.tasks.test_dedup_schedule.test_check_reads_mysql_without_submitting

## Inputs / Outputs

验证--check只校验SQL配置、不创建真实任务。 使用测试替身，禁止真实网络和数据库写入。

## SQL / ES

只断言生产代码构造的配置/任务SQL或HTTP行为，无真实SQL/ES写入。

