# kdb.retrieval.ingestion.similarity_cleanup.relations_for

## Inputs / Outputs

规范字段similarity_info与历史simility_info均读取；仅接受数组内同类型related_id及允许的duplicate/overlap/conflict。空数组和uncertain忽略，非法结构计数。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。

新旧字段同时存在时，以similarity_info为准，包括空数组；只有新字段缺失才读取simility_info，防止复活历史已被替换的关系。
