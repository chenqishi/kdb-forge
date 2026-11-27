# kdb.entrypoints.http.retrieval.review_cleanup.knowledge_similarity_cleanup

## Inputs

POST /knowledge_similarity_cleanup。client 必填，cleanup_policy 默认为 keep_preferred。

## Outputs

keep_preferred 提交现有离线保留任务并转回 task_id 或排队冲突；reject_marked 同步返回真实审核计数。dry_run 仅预览相应策略。

## SQL / ES

直接驳回仅读写当前服务的 ES；离线任务由任务服务管理。

## Source

`src/kdb/entrypoints/http/retrieval/review_cleanup.py`
