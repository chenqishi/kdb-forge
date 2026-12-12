# kdb.mining.tasks.deduplication._selection_record

## Signature

`_selection_record(record)`

## Inputs

选中知识的ES_source及ID。

## Outputs

保留内容指纹、并发审核检查及范围必需字段，省去向量；不修改原记录。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`

