# kdb.mining.tasks.submission.dedup_batch.wait_for_task

## Signature

`wait_for_task(api_base_url, task_id, *, poll_interval=30, poll_timeout=21600, session=requests)`

## Inputs / Outputs

每poll_interval秒调用已有GET /task_info，直到终态或监控超时。成功需run_status=3且task_result.status=complete。返回任务状态、task_result等；短暂查询失败继续到总截止时间。监控超时抛TimeoutError，不修改任务状态，不停止实际工作进程。

## SQL / ES

只读HTTP，无直接SQL/ES写入。

