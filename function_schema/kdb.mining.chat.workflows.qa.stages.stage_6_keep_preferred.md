# kdb.mining.chat.workflows.qa.stages.stage_6_keep_preferred

## Inputs

当前任务 ID、实际索引、入库统计文件。

## Outputs

在受任务时限控制的子进程中运行 chatqa_cleanup，返回子进程是否成功。

## SQL / ES

经 TaskStatusUpdater 写 dops_task_kggen_info.task_stage 为 similarity_cleanup。ES 操作委托给清理入口。
