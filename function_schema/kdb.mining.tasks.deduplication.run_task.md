# kdb.mining.tasks.deduplication.run_task

## Signature

`run_task(script_dir, task_id, task_info)`

## Inputs

任务运行目录、单一任务ID及启动参数。

## Outputs

建立独立执行产物目录，先快照选取/估算，再分批调用现有DedupJob；默认keep_old携带current_only=true，仅软删当前选中的较新完整重复项，不改候选，冲突仅记录；关系仅依标题正文。写任务进度、实际Token用量、报告和journal。失败/待重检不能标完整成功；重启重新选择仍未完成记录。SQL仅经既有status updater更新任务；知识写入经既有store/CAS/journal。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`


## Candidate batching update

读取batch_size与SQL发布解耦。progress回调只更新内存，达到30秒有完成活动时发布SQL；开始/结束/异常强制发布，不每条SQL写入。JSONL继续逐条保存，summary累计计数跨读取批次不重复。

向job.run传入record_concurrency（默认4），实际并发与因先前写入而重新分析的次数记录在summary。完成/异常时记录任务进程的wall_seconds、cpu_seconds、average_cpu_cores和peak_rss_mb；包含全部线程，RSS为进程生命周期高水位，不表示宿主机所有服务或远端模型/ES的资源。
