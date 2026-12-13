# kdb.retrieval.application.queries.query_remote_service

## Signature

`async query_remote_service(text, index_names, condition_dicts, size=10, search_type='qa', data_type='text', use_synonyms=False, exclude_condition_dicts=None, ontology_constraint=None)`

## Inputs

接收检索文本、目标索引、正向筛选组、候选数量和排序选项。`exclude_condition_dicts` 是可选的排除组列表，`ontology_constraint` 是可选本体短语过滤条件，随其他参数转交给当前的 `SearchDataInterface.search_data_by_query`。

## Outputs

返回检索结果与总数。底层未返回结果对象时返回 `(None, 0)`。

## SQL

无。检索由 Elasticsearch 执行。

## Source

`src/kdb/retrieval/application/queries.py`
