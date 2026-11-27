# kdb.entrypoints.http.tasks.routes.restart_task

## Signature

`restart_task()`

## Inputs / Outputs

原POST /restart_task，task_id必填，保留既有响应。knowledge_dedup在重置/入队前与start_task共用同index+类型互斥，已排队或同范围存在其他活动任务返回409及对应task_id。其他任务类型沿用原行为。

## SQL / ES

读取/重置rufitai.dops_task_kggen_info并加入原内存队列；不新增表、列或对外路由。


## 审核相似项处理扩展

knowledge_similarity_cleanup重启也规范化参数并参与两类知识任务互斥。
