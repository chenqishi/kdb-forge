# kdb.retrieval.ingestion.conflict_store.KnowledgeStore.recall

## Signature

`KnowledgeStore.recall(self, record, limit=60)`

## Inputs

`record` 为当前知识，`data_type` 必须是 `qa` 或 `segment`；标题与正文拼接为两路共用查询。`limit` 为 1..60 的整数，默认60，既限制每路有效候选数，也限制最终输出数。复用在线 `search_data` 分别执行文本和向量查询，embedding只计算一次；候选须已审核（`audit_result` 为0/1/2，包含不通过）或高质量（`quality_level=high`），不按分数、platform、行业或来源过滤。

## Outputs

同index、同类型、未删除且排除自身的候选列表。每路请求 `limit + 1` 条以补足自身占位，保留最多 `limit` 条有效候选；路内同一知识只计一次，跨路合并后按等权RRF排序（每路贡献 `1 / (60 + rank)`，rank从1开始），同分按知识ID稳定排序，最终最多 `limit` 条。原始文本/向量分数不参与融合，也不代表相关性或重复概率；相关性仍由后续rerank计算。返回候选保留正文和元数据，ES侧source_excludes排除title_embedding/content_embedding/indexes.embedding/image_indexes.embedding，减少无用传输；ES内部KNN、排序及当前查询向量计算不变，不原地修改输入。

任一路失败、embedding不可用、候选越过index/类型范围或缺少ID均抛错，不能降级成单路成功、无重复或完成；正常空结果允许另一成功路独立贡献候选。

## SQL / ES

无SQL。本函数只通过当前ES8接口读取 `self.index`，两路均过滤 `data_type` 与 `del_flag=0`，并使用attribute的OR分组表示“已审核或高质量”，在文本TopN及KNN取候选前生效。两路显式传 `score_filters=False`，外层资格条件进入 bool.filter，不因同时满足已审核与高质量而额外加分或挤掉其他有效候选；BM25/KNN 分数仍决定各路排序。其他检索调用保留原打分行为。不写ES，不新增字段或改变审核语义。目标知识的scan选取条件不受影响。

## Source

`src/kdb/retrieval/ingestion/conflict_store.py`

## Current behavior

离线任务、文档内容检查及leader召回工具共用分路召回与RRF；文档内容检查仅传Segment，快速在线查重不经过本函数。已完成记录不会因召回实现变化自动重检，需要调用方显式选择重跑范围。
