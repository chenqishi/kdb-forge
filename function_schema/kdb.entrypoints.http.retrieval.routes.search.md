# kdb.entrypoints.http.retrieval.routes.search

## Signature

`search(request: SearchRequest)`

## Inputs

- `request: SearchRequest`
  - `text`: non-empty query text.
  - `top_k`: maximum number of returned search items.
  - `score_threshold`: optional post-filter threshold on response `score`; values `<= -1` disable filtering.
  - `index_names`: optional comma-separated ES/OpenSearch index names.
  - `condition_dicts`: optional attribute filters passed to the search data interface.
  - `exclude_condition_dicts` (optional list of objects): exclude documents matching any nonempty group. Fields in a group are ANDed. List values match any of the supplied values. Both recall paths apply exclusions before selecting candidates.
  - `ontology_constraint` (optional `OntologyConstraint`): query-time phrase filter on existing parent fields (`title`/`synonyms_title`/`content`, first 6 `terms`, `slop=0`); when hits `< min_hits_fallback` (default `1`), falls back to an anchored query prepending `name` + first 2 distinct `terms` while keeping positive/exclusion filters. Omitted/`None` leaves query DSL byte-identical.
  - `search_type`, `data_type`, `use_synonyms`: ranking and similarity options passed through to the search data interface.

## Outputs

- `SearchResponse.results: List[SearchResult]`
  - Preserves the existing response fields: `q`, `a`, `content`, `score`, `ext_info`, `metadata`, `synonyms_title`.
  - Also exposes the ES document id from each raw result as `id`.
  - Also exposes the dataset from raw `dataset`, falling back to raw `_index` when `dataset` is absent.
  - Also exposes raw `insert_time` and `update_time` when present.
- Error fallback remains `SearchResponse(results=[SearchResult(q="检索结果错误", score=0.0)])`.

## SQL

- No SQL access.
- Reads search results indirectly from `SEARCH_DATA_INTERFACE.search_data_by_query()`, which delegates to ES/OpenSearch.

## Source

`src/kdb/entrypoints/http/retrieval/routes.py`。SQL 字段依据保留在上面的 SQL 契约中；没有真实 DDL 的部分不宣称完整表结构已核验。
