# kdb.retrieval.ingestion.conflict_store.KnowledgeStore.patch

## Signature

`KnowledgeStore.patch(self, expected, fields)`

## Inputs

核验当前内容、审核及expected中存在的quality_level/from_type快照，避免选取或判断期间已离开目标范围的知识被修改；journal写入前镜像后CAS局部更新，任何失败显式传播。

## Outputs

确认内容/审核/质量/来源快照后执行journal和CAS更新；变化时在journal/写入前拒绝，错误不能算作无重复或完成。仅写结果标记使用refresh=false，收到写入确认后返回并登记待刷新；title/content/del_flag变更使用refresh=true立即刷新受影响分片，使后续召回看到正文修订或软删除。两种路径都不使用wait_for。

## SQL / ES

无SQL。store通过当前ES8接口读写单一index；新增similarity_info(json list)与dedup_check(object)，不修改原审核语义。只有显式apply策略才能修改知识正文或del_flag。

## Source

`src/kdb/retrieval/ingestion/conflict_store.py`

## Current behavior

同index ES8边界，ES召回候选不限platform但要求已审核或高质量，目标可筛audit_result=-1/时间/task_id/未完成。核对快照后先journal再CAS；非NotFound读取失败不可隐藏。结果标记的搜索可见性在批次结束由refresh_pending统一确认；实时GET仍读取已确认的最新写入。立即刷新的正文/删除写入不能清空其他分片尚待刷新的标记。
