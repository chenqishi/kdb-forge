# kdb.retrieval.engines.es8_search_interface.EsSearchInterfaceES8._build_search_query

## Signature

`_build_search_query(self, query: Mapping[str, Any], include_text: bool=True, include_vector: bool=True, vector_k: int=10, with_inner_hits: bool=False) -> Dict[str, Any]`

## Inputs

通用 query dict、BM25/vector 开关、KNN k。内部查询选项 `score_filters=False` 将属性/时间等资格条件放入外层 bool.filter；未指定时保留既有 bool.must 行为。

## Outputs

传给 ES8 `search(query=...)` 的 bool DSL。离线去重显式关闭过滤条件打分，审核与质量的 OR 分组只决定候选资格，不能因同时命中两个分组而获得额外分数；BM25、KNN 本身继续打分，KNN filter 仍在取 TopN 前生效。

## SQL

无。

## Source

`src/kdb/retrieval/engines/es8_search_interface.py`。SQL 字段依据保留在上面的 SQL 契约中；没有真实 DDL 的部分不宣称完整表结构已核验。
