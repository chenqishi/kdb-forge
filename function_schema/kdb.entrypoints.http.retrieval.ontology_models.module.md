# kdb.entrypoints.http.retrieval.ontology_models.module

## Signature

`kdb.entrypoints.http.retrieval.ontology_models (module)`

## Inputs

按设计 v8 对应文档模型、请求模型或模块参数；Python 3.9 / Pydantic v2。

## Outputs

创建默认app=''、status=active、audit_status=pending（未审核）；统一更新请求app/data_json/status/audit_status均可选（至少更新一项正文或状态）；独立启停请求接受必填status及可选app；Get/Delete请求接受可选app；Select请求接受可选app（默认''）。所有元数据、完整/大纲/选取、OntologyScope及document响应均常驻app与audit_status；SelectResponse.scope包含app_client_product与app_client；详情和列表默认approved，列表默认app=''并支持app=all。

Pydantic v2 strict/extra=forbid模型，描述文档或HTTP请求/响应的字段、默认值、长度、类型和Literal枚举；不执行IO。节点列表项 `OntologyNodeListItem` 在 `OntologyNodeMeta` 上增加可选 `data_json`（默认 None，仅 `include_document=true` 时返回），供 `NodeListResponse.items` 使用。文档的跨节点唯一性/引用校验交validation；HTTP请求错误交按ontology tag作用的400处理器。Get/Update/UpdateStatus/Delete请求的ontology_id为body内32位小写hex；Delete的revision也是body字段。创建回OntologyMeta；详情采用OntologyFull/OntologyOutline联合类型；列表采用OntologyListItem；选取采用SelectedOntologyDocument/OntologyOutline联合类型并保留原字段集合。

## SQL

无直接 SQL。

## Source

`src/kdb/entrypoints/http/retrieval/ontology_models.py`。设计依据：业务本体实现级设计说明书 v8；实现中的最小修正见 `docs/api.md` 的业务本体说明。
