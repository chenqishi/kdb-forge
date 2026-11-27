# kdb.retrieval.ingestion.conflict_jobs.DedupJob.run

## Signature

`DedupJob.run(self, records, *, policy='record_only', dry_run=False, insert_new=False, max_records=500, sink=None, current_only=False, progress=None, record_concurrency=1)`

## Inputs

current_only可选，默认false；为true时只允许keep_old/record_only，将动作限定于当前目标，不修改候选。处理前复核选取快照与最新正文/审核，以及快照中存在的质量/来源字段；变化项跳过。

record_concurrency为1..4整数，核心默认1。ES知识可并发只读分析，内存/在途窗口不超过该值；任意离线记录存在时整批回到串行以保留离线前后依赖。删除、修订、结果落盘和进度回调始终由主线程按输入顺序执行。窗口内先前发生插入/软删/正文修订时，其余预计算结论不再用于写入，重新读取、验证并分析；被先前删除或修改了选取内容的目标跳过。现有journal/CAS和保留者复核继续生效。

见源码签名。逐条增量，当前批次新知识作为额外候选，逐条输出JSONL；失败仍输出结果且报告失败。

progress为可选内存进度回调，跳过/成功/失败后均通知累计计数；回调本身决定持久化节流，核心job不访问SQL。

## Outputs

逐条增量，当前批次新知识作为额外候选，逐条输出JSONL；失败仍输出结果且报告失败。 错误不能算作无重复或完成。

非dry_run在本批次处理完后调用store.refresh_pending，再返回报告；没有异步标记写入时不访问ES。刷新失败向调用者传播，不能返回完整成功。处理过程异常中断或强杀时不依赖finally补刷，已确认写入仍由ES定时刷新变为可搜索。

## SQL / ES

无SQL。store通过当前ES8接口读写单一index；新增similarity_info(json list)与dedup_check(object)，不修改原审核语义。只有显式apply策略才能修改知识正文或del_flag。

## Source

`src/kdb/retrieval/ingestion/conflict_jobs.py`

## Current behavior

单index增量，Top60，阈值默认0.1、共享词默认1；三策略；内容变化/部分失败可重检。未入库先写离线标记，insert_new时先确认插入；正文变更重建向量及待审，重写多模态正文需人工核实。

进度回调在知识异常处理边界之外执行，回写失败必须向任务传播，不得改记为知识判定失败或对已跳过知识补写failed标记。
