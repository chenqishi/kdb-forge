# kdb.entrypoints.http.retrieval.review_cleanup.knowledge_similarity_cleanup

## Inputs

POST /knowledge_similarity_cleanup。client 必填，cleanup_policy 默认为 keep_preferred。

## Outputs

keep_preferred 提交离线保留任务并返回 task_id 或排队冲突。reject_marked 同步返回命中数 matched_count、已软删除数 deleted 与逐类异常计数。兼容字段 rejected 固定为 0。dry_run 预览各自的策略。

## SQL / ES

同步软删除读写当前服务的 ES。离线任务由任务服务管理。

## Source

`src/kdb/entrypoints/http/retrieval/review_cleanup.py`
