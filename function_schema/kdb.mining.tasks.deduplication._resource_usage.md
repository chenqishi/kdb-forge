# kdb.mining.tasks.deduplication._resource_usage

## Signature

`_resource_usage(started, cpu_started)`

## Inputs / Outputs

任务开始的perf_counter/process_time。返回wall_seconds、cpu_seconds、average_cpu_cores及Linux进程高水位peak_rss_mb；CPU覆盖线程，0.1核心约为单核10%。只报告当前任务进程，不能当作整个宿主机的使用量。

## SQL / ES

无；读取标准库进程统计，无后台采样或新增依赖。

## Source

`src/kdb/mining/tasks/deduplication.py`
