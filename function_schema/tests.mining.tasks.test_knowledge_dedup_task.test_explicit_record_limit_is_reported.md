# tests.mining.tasks.test_knowledge_dedup_task.test_explicit_record_limit_is_reported

## Signature

`test_explicit_record_limit_is_reported(task_environment)`

## Inputs

两条目标，显式max_records=1。

## Outputs

选取数量及Token限定一条，selection_truncated=true；估算不调用模型。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

