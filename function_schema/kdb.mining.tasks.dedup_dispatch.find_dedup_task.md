# kdb.mining.tasks.dedup_dispatch.find_dedup_task

## Signature

`find_dedup_task(connector, task_info, *, since=None, exclude_task_id=None)`

## Inputs / Outputs

用已配置MySQL连接器按index+data_type查去重任务。默认只查询run_status 0/2/4；since给出时另查询该时间之后创建的任务以核对提交超时。排除指定task_id。返回匹配任务字典或None，连接/SQL/坏JSON错误显式抛出，不当作无任务。

## SQL / ES

读取rufitai.dops_task_kggen_info的task_id、task_info、run_status、create_time；WHERE task_type=knowledge_dedup。当前表结构已于2026-11-24通过生产SHOW COLUMNS核验。参数化SQL，无写入；连接和游标最终归还。


## 审核相似项处理扩展

新增task_types参数，默认仍仅knowledge_dedup供调度恢复使用；提交保护显式查询knowledge_dedup和knowledge_similarity_cleanup两类。返回task_type，以区别正在进行的清理和已完成的去重任务。SQL WHERE task_type IN参数化列表，读取字段增加task_type。
