# kdb.entrypoints.http.retrieval.ontology_routes.select_ontology

## Signature

`select_ontology(body: SelectOntologyRequest, service: OntologyService=Depends(get_service))`

## Inputs

client/product/app默认空串（app非空时必须同时传client且不接受all，否则400）；name可选精确匹配；include_document默认true。不提供绕过审核、生效或软删条件的参数。 service经Depends(get_service)注入。

## Outputs

success/message/scope/fallback/request/ontology（request含client/product/app）。按app_client_product→app_client→client_product→client→industry→global只选未删、active且approved的整行，其他APP行不参与；待审、驳回或停用行回落符合条件的上层行。无匹配200/ontology=null/scope=none/fallback=true；有匹配按(client,product,app)计算fallback。文档/outline视图均含app与两个状态，永不合并。日常不需回落时优先用list_ontologies/get_ontology。

## SQL

无直接 SQL，经 service → repository；复用 dops_ontology 与共享 MySQL 连接池。

## Source

`src/kdb/entrypoints/http/retrieval/ontology_routes.py`。设计依据：业务本体实现级设计说明书 v8；实现中的最小修正见 `docs/api.md` 的业务本体说明。
