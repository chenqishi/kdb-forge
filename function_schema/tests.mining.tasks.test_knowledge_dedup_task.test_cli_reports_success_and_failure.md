# tests.mining.tasks.test_knowledge_dedup_task.test_cli_reports_success_and_failure

## Signature

`test_cli_reports_success_and_failure(task_environment, tmp_path, capsys, failed)`

## Inputs

真实任务CLI，模型成功/失败。

## Outputs

参数传入真实控制器；成功0失败1，stdout汇总和SQL状态一致。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

