# kdb.mining.tasks.deduplication.estimate_task

## Signature

`estimate_task(task_info, script_dir=None)`

## Inputs

task_info及可选运行目录。

## Outputs

复用规范化参数与select_and_estimate，供/task_access返回选取范围和Token估算；不写知识或SQL任务记录。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`

