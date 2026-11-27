# kdb.mining.tasks.deduplication.normalize_task_info

## Signature

`normalize_task_info(task_info)`

## Inputs

任务参数字典；使用DedupTaskOptions校验；client/index必须为单一索引标识，时间为ISO日期时间且since不晚于until。

## Outputs

返回补齐默认值、来源别名和index的字典；错误抛ValueError，在HTTP入队前反馈400。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`


## Candidate batching update

新增candidate_batch_size整数1..60，默认20，独立于读取batch_size=100；原业务范围默认不变。

record_concurrency整数1..4，默认4，控制最多同时分析的知识条数；读取批次和单次LLM候选数仍是独立参数。写入保持顺序。
