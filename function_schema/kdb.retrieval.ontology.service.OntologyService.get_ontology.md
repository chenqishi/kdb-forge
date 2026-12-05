# kdb.retrieval.ontology.service.OntologyService.get_ontology

## Signature

`OntologyService.get_ontology(self, ontology_id: str, view: str='full', include_deleted: bool=False, audit_status: str='approved', app: Optional[str]=None) -> dict`

## Inputs

body.ontology_id、可选body.app（None表示不限制，传具体值含空串时校验与行app一致，不接受all）；query的view=full/document/outline默认full、include_deleted默认false、audit_status默认approved，可传pending/rejected/all。

## Outputs

默认只返回未删且approved的记录；审核与软删筛选独立，all仅放开审核条件，app不匹配或审核/软删不满足返回404。full含元数据（含app）、文档、del_flag、document_bytes；document顶层含ontology_id/app/status/audit_status/revision/document；outline含作用域（含app）、两个状态、版本、更新时间、类/属性和计数。非法view/app或审核筛选400。

## SQL

无直接 SQL，通过 OntologyRepository 访问 dops_ontology；元信息及纯校验不连接数据库。

## Source

`src/kdb/retrieval/ontology/service.py`。设计依据：业务本体实现级设计说明书 v8；实现中的最小修正见 `docs/api.md` 的业务本体说明。
