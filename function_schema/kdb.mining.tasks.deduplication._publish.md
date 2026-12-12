# kdb.mining.tasks.deduplication._publish

## Signature

`_publish(updater, task_id, summary, stage, run_status=None)`

## Inputs

现有TaskStatusUpdater、任务ID、汇总、阶段及可选运行状态。

## Outputs

更新原SQL任务结果/阶段/状态，任一未确认持久化即报错，避免继续执行未记录任务。SQL经既有updater，仅更新rufitai.dops_task_kggen_info的task_result/task_stage/run_status/update_time；字段依据既有TaskStatusUpdater._update_task_status契约。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`

