# kdb.mining.tasks.deduplication.module

## Signature

`DedupTaskOptions`

## Inputs

启动参数模型：client必填；index默认client；data_type=qa、unaudited=true、quality_level=high、from_type=chatqa、only_unchecked=true、policy=keep_old、dry_run=false、estimate_only=false；默认处理全部范围，batch_size=100；可设置时间、源task_id、候选limit/阈值、模型配置路径。

## Outputs

严格校验参数，不调用外部服务；chatqa映射存量物理来源chat_auto。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`

