# kdb.retrieval.ingestion.conflict_jobs.DedupJob.apply

## Signature

`DedupJob.apply(self, result, policy='record_only', *, dry_run=False, insert_new=False, current_only=False)`

## Inputs

按策略修改：duplicate留新/留旧，conflict修订旧内容且重置待审；失败不标记完成；离线新数据未入库时仅生成待执行计划。current_only默认为false，供任务默认keep_old使用时为true：仅当前知识比完整重复候选新才丢弃当前，不清理其他候选，冲突只记录；该范围模式只允许keep_old/record_only。

## Outputs

按策略修改：duplicate留新/留旧，conflict修订旧内容且重置待审；失败仅保存failed检查状态，不写入本次similarity_info以免阻断未处理任务重试，已有关系保持不变；离线新数据未入库时仅生成待执行计划。错误不能算作无重复或完成。

## SQL / ES

无SQL。store通过当前ES8接口读写单一index；新增similarity_info(json list)与dedup_check(object)，不修改原审核语义。只有显式apply策略才能修改知识正文或del_flag。

## Source

`src/kdb/retrieval/ingestion/conflict_jobs.py`

## Current behavior

单index增量，Top60，阈值默认0.1、共享词默认1；三策略；内容变化/部分失败可重检。未入库先写离线标记，insert_new时先确认插入；正文变更重建向量及待审，重写多模态正文需人工核实。
