# kdb.retrieval.ingestion.conflict_check.topic_terms

## Signature

`topic_terms(record, aliases=None)`

## Inputs

知识记录与可选aliases映射。复用keywords、tags、topics、ext_info.topics，兼容字符串或字符串列表；同时提取标题/正文词语。行业词表的全部标准词及别名均可用，client和行业元数据不限制用词。aliases沿用任务级规范词覆盖。

## Outputs

返回规范主题词set；先统一品牌别名再分词，排除虚词及资源中的通用词（例如条约、要求、平台），不会因同词的多个别名重复计数。已有标签直接复用，缺少时仍可从知识正文提取；词表之外的业务词不被一律丢弃。无需LLM、embedding或数据库，不原地修改记录。词表错误显式抛出。

## SQL / ES

无SQL/ES；只读进程内行业词表及输入记录。原文仅用于初筛，重复/冲突仍由后续LLM及证据校验决定。

## Source

`src/kdb/retrieval/ingestion/conflict_check.py`

## Current behavior

同类型候选比较；重排0..1分数与主题规则；duplicate/overlap/conflict/different/uncertain，证据须在两侧原文逐字找到。政策冲突须确认共同生效版本/时段，否则uncertain。different仅计入evaluated_ids，不写关系；模型错误显式failed。
