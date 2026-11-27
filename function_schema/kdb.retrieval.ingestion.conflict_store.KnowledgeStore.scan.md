# kdb.retrieval.ingestion.conflict_store.KnowledgeStore.scan

## Signature

`KnowledgeStore.scan(self, kind, *, since=None, until=None, unaudited=False, task_id=None, only_unchecked=True, quality_level=None, from_type=None, missing_similarity_info=False)`

## Inputs

用原scroll_search按类型/新增时间/待审/源任务过滤；可选quality_level/from_type为精确字段过滤。missing_similarity_info启用时只选_source中不存在similarity_info或兼容旧拼写simility_info的记录，空列表也视为已有结果。由于similarity_info的mapping为enabled=false，不使用ES exists判断。

## Outputs

返回范围内记录并在本地复核index、类型、未删除、审核、质量和来源；跳过同内容已完成记录及指定的已有结果。异常不能算无重复或完成，结束/异常关闭scroll迭代器。所有新增筛选默认关闭，保留已有CLI/harness范围。

## SQL / ES

无SQL。store通过当前ES8接口读写单一index；新增similarity_info(json list)与dedup_check(object)，不修改原审核语义。只有显式apply策略才能修改知识正文或del_flag。

## Source

`src/kdb/retrieval/ingestion/conflict_store.py`

## Current behavior

同index ES8边界，ES召回候选不限platform但要求已审核或高质量，目标可筛audit_result=-1/时间/task_id/未完成。修改先journal，再核对内容/审核及CAS版本；非NotFound读取失败不可隐藏。
