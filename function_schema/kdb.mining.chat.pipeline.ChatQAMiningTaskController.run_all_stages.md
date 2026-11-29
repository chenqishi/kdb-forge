# kdb.mining.chat.pipeline.ChatQAMiningTaskController.run_all_stages

## Inputs

ChatQA 任务控制器、同一 task_id 的上传检查点。

## Outputs

依次执行挖掘、审核、转换、上传和本批 keep_preferred。上传完毕的重试从清理继续，清理失败向任务写入统计并返回 False。

## SQL / ES

通过 TaskStatusUpdater 更新 dops_task_kggen_info 的 task_stage、run_status、task_result 等既有字段。
