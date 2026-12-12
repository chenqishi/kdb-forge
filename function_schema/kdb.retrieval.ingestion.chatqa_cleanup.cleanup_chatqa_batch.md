# kdb.retrieval.ingestion.chatqa_cleanup.cleanup_chatqa_batch

## Inputs

目标索引的 CleanupStore、ChatQA 来源任务 ID、延迟构造批量判定作业的函数、任务产物目录、dry_run。

## Outputs

返回本批选取、模型检查、复用、关系、计划及实际软删除数量和状态。先完成本批判定，再按直接关系执行一次 keep_preferred。dry_run 只计算结果。

## SQL / ES

无 SQL。ES 按任务 ID、chat_auto、待审、high、qa 选择起点，同索引实时读取直接关联项。先保存 similarity_info/dedup_check，再按版本软删并记录保留 ID 与回退日志。
