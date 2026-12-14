# kdb.retrieval.ontology.schema.module

## Signature

`python -m kdb.retrieval.ontology.schema --write | --check`

## Inputs

--write或--check（二选一）；读取OntologyDocument.model_json_schema()，以及schema.py内的版本/大小/分页/状态/作用域/保留键常量。

## Outputs

status_values为active/inactive，audit_status_values=pending/approved/rejected；默认active/pending。scope_values为app_client_product/app_client/client_product/client/industry/global/none，并导出SCOPE_CODE_PATTERN供作用域与app编码校验复用。audit_status是文档保留字段（extensions豁免保持）；app不放入data_json也不加入reserved_fields，由文档模型extra=forbid在根级拦截。

模型单一真值生成 Draft 2020-12 JSON Schema，固定$id、indent=2、ensure_ascii=False、sort_keys=True和末尾换行。--write覆盖包内ontology.schema.json；--check一致退出0，否则1。不导入仓储/HTTP，不连接数据库；模块再导出限制常量与枚举（MAX_DOCUMENT_BYTES=10MiB、WARN_DOCUMENT_BYTES=2MiB、MAX_SEARCH_TOP_K=10000 及 models.py 集合上限常量）；DEFAULT_PAGE_SIZE=100、MAX_PAGE_SIZE=100，由路由、service和repository复用。

## SQL

无直接 SQL。

## Source

`src/kdb/retrieval/ontology/schema.py`。设计依据：业务本体实现级设计说明书 v8；实现中的最小修正见 `docs/api.md` 的业务本体说明。
