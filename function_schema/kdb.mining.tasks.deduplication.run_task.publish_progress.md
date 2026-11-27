# kdb.mining.tasks.deduplication.run_task.publish_progress

## Inputs

当前读取批次的内存计数和批次开始的累计基线。

## Outputs

更新内存计数；仅距上次回写达到30秒且有完成活动时更新任务结果和阶段。启动/结束/异常强制回写；不每条知识写SQL，不依赖100条读取批次结束。

## SQL / ES

仅经_publish/TaskStatusUpdater沿用任务表task_result和task_stage字段；不新增表列，无ES操作。

## Source

`src/kdb/mining/tasks/deduplication.py`
