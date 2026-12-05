# kdb.retrieval.ontology.service.OntologyService.select_ontology

## Signature

`OntologyService.select_ontology(self, client: str='', product: str='', name: Optional[str]=None, include_document: bool=True, app: str='') -> dict`

## Inputs

client/product/app默认空串（app非空时必须同时传client且不接受all，否则400）；name可选精确匹配；include_document默认true。不提供绕过审核、生效或软删条件的参数。

## Outputs

success/message/scope/fallback/request/ontology（request含client/product/app）。按app_client_product→app_client→client_product→client→industry→global只选未删、active且approved的整行，其他APP行不参与；待审、驳回或停用行回落符合条件的上层行。无匹配200/ontology=null/scope=none/fallback=true；有匹配按(client,product,app)计算fallback。文档/outline视图均含app与两个状态，永不合并。日常不需回落时应优先用list_ontologies/get_ontology。

## SQL

无直接 SQL，通过 OntologyRepository 访问 dops_ontology；元信息及纯校验不连接数据库。

## Source

`src/kdb/retrieval/ontology/service.py`。设计依据：业务本体实现级设计说明书 v8；实现中的最小修正见 `docs/api.md` 的业务本体说明。
