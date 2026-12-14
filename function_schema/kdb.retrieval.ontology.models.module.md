# kdb.retrieval.ontology.models.module

## Signature

`kdb.retrieval.ontology.models (module)`

## Inputs

按设计 v8 对应文档模型、请求模型或模块参数；Python 3.9 / Pydantic v2。

## Outputs

Pydantic v2 strict/extra=forbid模型，描述文档或HTTP请求/响应的字段、默认值、长度、类型和Literal枚举；不执行IO。导出集合上限常量（object_types=2000、attributes_per_object=500、relations=5000、value_sets=2000、values_per_set=500、rules=2000、terms=10000、alias_per_node=50）。文档的跨节点唯一性/引用校验交validation；HTTP请求错误交专属400处理器。

## SQL

无直接 SQL。

## Source

`src/kdb/retrieval/ontology/models.py`。设计依据：业务本体实现级设计说明书 v8；实现中的最小修正见 `docs/api.md` 的业务本体说明。
