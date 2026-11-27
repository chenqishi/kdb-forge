# tests.mining.tasks.test_knowledge_dedup_task.test_failed_status_persistence_prevents_processing

## Signature

`test_failed_status_persistence_prevents_processing(task_environment, tmp_path)`

## Inputs

SQL任务状态持久化返回False。

## Outputs

模型/知识处理不会启动，任务和本地产物明确失败。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

