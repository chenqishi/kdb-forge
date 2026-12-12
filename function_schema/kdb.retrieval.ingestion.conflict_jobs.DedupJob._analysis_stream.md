# kdb.retrieval.ingestion.conflict_jobs.DedupJob._analysis_stream

## Signature

`DedupJob._analysis_stream(self, selected, concurrency)`

## Inputs / Outputs

并发1只yield序号供原串行流程处理；并发2..4用线程池，每窗口最多concurrency个分析，按输入顺序yield序号/结果/窗口起点。仅主线程累加usage。消费中断时关闭线程池并收齐已启动请求的usage，不依赖finally写业务检查点。

## SQL / ES

无SQL；仅现有store及模型边界。分析不执行删除、修改或标记写入。

## Source

`src/kdb/retrieval/ingestion/conflict_jobs.py`
