# tests.mining.tasks.test_knowledge_dedup_task.test_http_submission_and_estimation

## Signature

`test_http_submission_and_estimation(monkeypatch)`

## Inputs

Flask原路由、内存SQL入队边界与估算结果。

## Outputs

client-only启动新类型，规范参数持久化/入队；/task_access只估算不入队，非法client返回400。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

