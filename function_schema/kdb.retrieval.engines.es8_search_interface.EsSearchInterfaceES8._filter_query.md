# kdb.retrieval.engines.es8_search_interface.EsSearchInterfaceES8._filter_query

## Signature

`_filter_query(cls, query: Mapping[str, Any], include_default_del_flag: bool=True) -> Dict[str, Any]`

## Inputs

通用 query dict、是否自动加 `del_flag=0`。可选的 `exclude_condition_dicts` 为属性条件组列表，字段和值的映射沿用 `attribute`；可选的 `ontology_constraint` 在 `mode="phrase_filter"` 时取前 6 个去重 `terms` 在 `title`/`synonyms_title`/`content` 上构造 `multi_match(type="phrase", slop=0)` 预过滤子句，不改动 ES mapping。

## Outputs

供 ES8 文本检索和 KNN 预过滤共用的查询。正向条件保留原有的时间、属性和软删除规则。非空排除组通过 `bool.must_not` 排除，组内字段为 AND，组间为 OR。排除组中的 `del_flag` 仅参与该组匹配。

## SQL

无。

## Source

`src/kdb/retrieval/engines/es8_search_interface.py`。SQL 字段依据保留在上面的 SQL 契约中；没有真实 DDL 的部分不宣称完整表结构已核验。
