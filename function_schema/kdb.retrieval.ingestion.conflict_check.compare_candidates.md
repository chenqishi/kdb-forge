# kdb.retrieval.ingestion.conflict_check.compare_candidates

## Signature

`compare_candidates(current, candidates, rerank, judge, threshold=None, min_shared_topics=0, aliases=None, *, judge_many=None)`

## Inputs

待比较知识、同一 index 的候选列表、重排函数、LLM 判定函数及可选分数阈值。只比较同一 data_type 的 qa 或 segment；候选由调用方限定 index。重排函数返回与输入顺序对应的相关分数；判定函数返回关系、理由与两条原文证据。

先执行同类型/自身检查与本地主题词初筛，再仅对剩余候选调用重排，按分数过滤后交给LLM。启用主题门槛时当前知识只提取一次topic_terms；所有行业词可用，行业分类不参与过滤。所有候选被本地过滤时不请求重排或LLM。

## Outputs

返回 similarity_info、比较状态、候选数量和失败信息。different 不写入 similarity_info；不确定或证据不属于原文时保留 uncertain。任一请求失败标记 failed，不当成无重复。

candidate_count仍为初始同类型候选数，filtered_count包含主题及分数两层过滤。filter_details中主题预筛项的relevance_score为null，表示没有请求重排，不伪造0分；重排过滤及similarity_info的分数仍为实际float，关系schema不变。

## SQL

无；函数不直接访问数据库或写入。

## Current behavior

同类型候选比较；重排0..1分数与主题规则；duplicate/overlap/conflict/different/uncertain，证据须在两侧原文逐字找到。政策冲突须确认共同生效版本/时段，否则uncertain。different仅计入evaluated_ids，不写关系；模型错误显式failed。

## Source

`src/kdb/retrieval/ingestion/conflict_check.py`

## Candidate batching update

先做同类型/自身/分数/主题过滤，再把剩余候选交给judge_many。批量回调返回按输入顺序的dict或Exception，数量必须完全匹配；省略judge_many时自动识别judge所属对象的批量方法；没有批量方法的旧回调保持兼容，check_batch也因此复用生产ModelGateway批量能力。外部status/counts/similarity_info/errors/evaluated_ids字段保持不变；证据原文和冲突scope逐项校验，任一格式失败使本条failed。
