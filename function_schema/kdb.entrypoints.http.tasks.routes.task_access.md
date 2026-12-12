# kdb.entrypoints.http.tasks.routes.task_access

## Signature

`task_access()`

## Inputs

原/task_access JSON task_type/task_info；增加knowledge_dedup选取及Token估算。

## Outputs

保留原文档估算；knowledge_dedup返回实际选中数量、参数及明确estimated的Token，参数错误400、外部失败500，不创建任务、不执行模型或知识写入。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/entrypoints/http/tasks/routes.py`


## 审核相似项处理扩展

增加knowledge_similarity_cleanup只读规划，返回计划计数/至多100条示例/零Token估算。
