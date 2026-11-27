# kdb.entrypoints.http.tasks.routes.stop_task

## Signature

`stop_task()`

## Inputs

现有POST /stop_task请求的task_id。

## Outputs

终止进程并等待退出后释放资源，knowledge_dedup同时将task_result.status置stopped与run_status=1原子回写。保留已发布计数，强杀不依赖子进程finally。接口返回结构不变。

## SQL / ES

通过records现有契约更新rufitai.dops_task_kggen_info的run_status、task_stage、task_result、update_time；不新增字段。batch_limits无SQL。

## Source

`src/kdb/entrypoints/http/tasks/routes.py`

## 审核相似项处理扩展

knowledge_similarity_cleanup停止同样原子保存run_status=1及task_result.status=stopped；保留已发布计数和产物路径。
