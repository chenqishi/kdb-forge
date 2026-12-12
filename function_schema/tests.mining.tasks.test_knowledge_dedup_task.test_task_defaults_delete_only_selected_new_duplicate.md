# tests.mining.tasks.test_knowledge_dedup_task.test_task_defaults_delete_only_selected_new_duplicate

## Signature

`test_task_defaults_delete_only_selected_new_duplicate(task_environment, tmp_path)`

## Inputs

默认任务与含多个旧候选的真实控制流程。

## Outputs

仅选中一个目标并软删较新重复项，未选候选和其他范围不变；任务状态、实际Token、选取及执行产物完整。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

