# kdb.mining.tasks.submission.dedup_batch.run_schedules

## Signature

`run_schedules(connector, api_base_url, plan, *, poll_interval=30, poll_timeout=21600, session=requests, emit=None)`

## Inputs / Outputs

串行处理load_schedules产出的任务。先查活动任务，再POST /start_task；409跟踪已有任务。提交响应不确定时以请求前时间核对MySQL已有任务，不能盲目重发。等待每个任务终态再处理下一个；监控超时或提交结果不确定时停止本轮新增提交，保留已知task_id；确定失败可以继续下一client。返回完整/失败/监控超时的汇总、逐客户结果与配置错误。

## SQL / ES

读现有任务表以恢复/核对，不直接插入SQL或ES。POST既有/start_task由任务服务持久化任务；算法/范围/知识写入由现有knowledge_dedup负责。


## 审核相似项处理扩展

409若报告当前任务为knowledge_similarity_cleanup，则标记busy并跳过该客户，不把清理任务成功当作去重成功；下一客户继续，后续调度可补跑。
