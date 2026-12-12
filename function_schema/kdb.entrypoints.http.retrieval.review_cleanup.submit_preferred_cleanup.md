# kdb.entrypoints.http.retrieval.review_cleanup.submit_preferred_cleanup

## Inputs

接收已校验的审核页参数，读取服务端 KDB_TASK_SERVICE_URL，默认回环 6000。

## Outputs

单次 POST /start_task 提交 knowledge_similarity_cleanup，返回队列回执或业务错误；提交状态不明时返回 502。

## SQL / ES

只调用任务 HTTP，任务服务维护 rufitai.dops_task_kggen_info。

## Source

`src/kdb/entrypoints/http/retrieval/review_cleanup.py`
