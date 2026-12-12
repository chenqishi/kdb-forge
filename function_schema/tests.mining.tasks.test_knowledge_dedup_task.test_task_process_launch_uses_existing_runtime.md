# tests.mining.tasks.test_knowledge_dedup_task.test_task_process_launch_uses_existing_runtime

## Signature

`test_task_process_launch_uses_existing_runtime(monkeypatch, tmp_path)`

## Inputs

替换Popen外部边界并设置含空格运行目录。

## Outputs

新任务通过当前解释器和模块、原任务参数/环境/cwd启动；返回PID且不真实启动进程。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

