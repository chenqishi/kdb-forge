# kdb.entrypoints.cli.knowledge_dedup.main

## Signature

`main(argv=None)`

## Inputs

knowledge/document子命令；显式index及输出路径，默认record_only，可dry-run/estimate-only；失败退出2，逐条报告、summary及离线knowledge输出。

## Outputs

显式结构化结果；不把失败当完成。

## SQL / ES

无SQL。经单index检索/去重函数访问ES；服务端配置不可由工具参数覆盖。

## Current behavior

离线CLI，JSONL有界逐条处理、报告及summary、带标记knowledge和ready产物；默认record_only，dry_run/estimate-only只预览或估算，失败退出2。

## Source

`src/kdb/entrypoints/cli/knowledge_dedup.py`

## Candidate batching update

知识及文档模式经共享job/model批量判断；估算透传有效模型预算。CLI参数、JSONL/summary/离线knowledge/ready格式及退出码保持不变。

知识模式新增--record-concurrency 1..4，默认1，传给job.run；包含离线输入时核心仍串行。候选预筛项relevance_score可为null，表示未调用重排；similarity_info中关系分数仍为float。
