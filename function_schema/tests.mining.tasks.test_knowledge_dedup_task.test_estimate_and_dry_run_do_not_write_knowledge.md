# tests.mining.tasks.test_knowledge_dedup_task.test_estimate_and_dry_run_do_not_write_knowledge

## Signature

`test_estimate_and_dry_run_do_not_write_knowledge(task_environment, tmp_path, mode)`

## Inputs

estimate_only或dry_run。

## Outputs

估算不调用模型；两种模式均不写知识，返回完整任务结果。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

