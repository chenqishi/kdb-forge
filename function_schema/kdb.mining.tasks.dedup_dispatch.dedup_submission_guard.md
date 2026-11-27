# kdb.mining.tasks.dedup_dispatch.dedup_submission_guard

## Signature

`dedup_submission_guard(task_type, task_info, *, exclude_task_id=None)`

## Inputs / Outputs

任务服务提交/重启的上下文管理器；knowledge_dedup使用mining/tasks/state.py的进程级锁，在查已有任务到插入/入队期间持续持有。yield已有同index同类型活动任务或None；其他类型不加锁。依赖现有单进程任务服务，不提供跨服务实例的分布式队列锁。

## SQL / ES

通过find_dedup_task读取现有任务表，不新增表或写入。调用方在锁内执行已有任务写入。


## 审核相似项处理扩展

knowledge_similarity_cleanup与knowledge_dedup在同index+data_type下共用提交保护；只阻止当前活动任务，不改变其他任务类型。
