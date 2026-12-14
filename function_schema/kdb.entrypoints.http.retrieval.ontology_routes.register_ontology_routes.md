# kdb.entrypoints.http.retrieval.ontology_routes.register_ontology_routes

## Signature

`register_ontology_routes(app)`

## Inputs

既有retrieval FastAPI app，每个应用启动注册一次。

## Outputs

注册8条既有整篇动词式路径（POST /insert_ontology、/get_ontology、/list_ontologies、/update_ontology、/update_ontology_status、/delete_ontology、/select_ontology，GET /ontology_meta）与6条细粒度节点路径（POST /list_ontology_nodes、/get_ontology_node、/upsert_ontology_node、/audit_ontology_nodes、/delete_ontology_node、/search_ontology_nodes）；insert为201，其余成功200。`/list_ontology_nodes` 查询参数 `include_document=false` 默认不返回正文，响应模型 `response_model_exclude_none` 剔除空的 `data_json`，传 `true` 时每项带完整 `data_json`。注册OntologyError/RequestValidationError处理器，按request.scope中的route.tags是否包含ontology判定扁平错误信封，与URL或代理前缀无关；其他路径委托原同步/异步处理器或默认detail形态。不启动服务，不初始化连接，不改变原12条检索路由与8条既有本体路由对外契约。

## SQL

无直接 SQL，经 service/node_service → node_repository/repository；写入收拢至 dops_ontology_node 并在同事务汇总刷新 dops_ontology，复用共享 MySQL 连接池。

## Source

`src/kdb/entrypoints/http/retrieval/ontology_routes.py`。设计依据：业务本体实现级设计说明书 v8；实现中的最小修正见 `docs/api.md` 的业务本体说明。
