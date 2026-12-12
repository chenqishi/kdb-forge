# kdb.entrypoints.scheduled.knowledge_dedup.main

## Signature

`main(argv=None)`

## Inputs / Outputs

定时薄入口：解析MySQL配置、任务服务URL、可选client限制、轮询参数及--check。复用project_path解析默认路径。--check仅输出MySQL有效计划，不提交任务；执行模式调用run_schedules并输出JSON汇总。连接/参数/运行错误返回非零；无启用配置正常完成。

## SQL / ES

读取rf_app_offline_task；通过既有服务运行任务，不自行写业务知识。

