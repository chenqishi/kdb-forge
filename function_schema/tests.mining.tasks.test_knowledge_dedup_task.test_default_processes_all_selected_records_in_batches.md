# tests.mining.tasks.test_knowledge_dedup_task.test_default_processes_all_selected_records_in_batches

## Signature

`test_default_processes_all_selected_records_in_batches(task_environment, tmp_path)`

## Inputs

501条合格知识，无候选匹配。

## Outputs

默认不以500条截断，分批完成所有记录；内存不持有全部执行结果。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

