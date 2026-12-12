# tests.mining.tasks.test_knowledge_dedup_task.test_failed_check_remains_retryable

## Signature

`test_failed_check_remains_retryable(task_environment, tmp_path)`

## Inputs

第一次重排失败，第二次恢复。

## Outputs

失败仅写failed状态且无相似结果字段；不删除知识；重启同task_id重新选取并处理，产物目录分开。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

