# kdb.retrieval.ontology.node_repository

## Signature

`OntologyNodeRepository(connector=None, embedder=None)`：
- 整篇收拢写：`insert_bundle_document`、`replace_bundle_document`、`update_bundle_status`、`delete_bundle`
- 单节点读写与审核：`select_node_by_id`、`list_nodes_by_ontology_id`、`list_nodes`、`select_scope_nodes`、`upsert_node`、`audit_nodes`、`delete_node`
- 存量回填：`backfill_from_legacy(dry_run=False, include_deleted=False)`、`recompute_all_hierarchy_levels()`、`backfill_embeddings(batch_size=10, dry_run=False, force=False)`

## Inputs

- 已校验文档 `ValidatedDocument`、已校验单节点 `ValidatedNode`、作用域 `(client, product, app)`、逐条审核项及分页筛选条件。

## Outputs

- 返回 `node_id`/`ontology_id`、`OntologyNodeRow` 列表、总数或回填统计；DB 异常映射为 422/503/500 `OntologyError`，死锁 1213 重试一次。

## SQL

- 主写表：`dops_ontology_node`（见 `migrations/20261210_ontology_node.sql`），写事务显式 `REPEATABLE READ`。
- 汇总表：`dops_ontology`，同一写事务内由 `_materialize_legacy_row` 按 `ontology_id` 聚合刷新，不对外暴露独立绕过写路径。
- 读写字段：`id, node_id, ontology_id, client, product, app, node_type, node_key, name, alias_name, description, data_json, usages, scenes, parent_node_ids, hierarchy_level, content_hash, embedding, embedding_model, embedding_content_hash, status, audit_status, revision, create_time, update_time, del_flag`。写节点时在事务外按 `content_hash`/模型增量算 L2 归一化 `float32` 向量并 fail-open 持久化，审核/启停/改用途场景不触发重算。

## Source

`src/kdb/retrieval/ontology/node_repository.py`
