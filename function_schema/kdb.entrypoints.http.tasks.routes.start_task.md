# kdb.entrypoints.http.tasks.routes.start_task

## Signature

`start_task()`

## Inputs

原/start_task JSON task_type/task_info；新增knowledge_dedup类型及其严格参数校验。

## Outputs

保持原响应，规范化参数后调用原generate_task_id、insert_task_record及add_task_to_queue；参数错误400、存储错误500。SQL沿用rufitai.dops_task_kggen_info插入契约；不改变字段。

knowledge_dedup在现有单进程任务服务内使用dedup_submission_guard，按index+data_type检查run_status=0/2/4的已有任务，并持锁直到插入及入队。存在则409返回已有task_id；同一index不同类型、不同index不互相阻止。其他任务类型沿用原行为。SQL查询失败明确500，不绕过互斥继续提交。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/entrypoints/http/tasks/routes.py`


## 审核相似项处理扩展

增加knowledge_similarity_cleanup严格参数校验及入队；同范围两类知识任务互斥，409附带已有task_type，保持原code/msg/data格式。
