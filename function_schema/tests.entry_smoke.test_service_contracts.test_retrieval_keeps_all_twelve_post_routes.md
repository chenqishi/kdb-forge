# tests.entry_smoke.test_service_contracts.test_retrieval_keeps_all_twelve_post_routes

## Signature

`test_retrieval_keeps_all_twelve_post_routes()`

## Inputs

参数见当前签名与本文件所列的行为约束。

## Outputs

返回与副作用见下列具体契约；执行位置见 Source。

## Description

Inputs: synthetic request/config and monkeypatched service factories.
Outputs: exact twelve original POST routes plus the review POST /knowledge_similarity_cleanup and the seven ontology POST routes: /insert_ontology, /get_ontology, /list_ontologies, /update_ontology, /update_ontology_status, /delete_ontology, /select_ontology; current public SearchDataInterface retains category methods; lifespan creates one interface/modifier pair; update retains payload fields and no unnecessary embedding. No external I/O.
SQL: none.
Source: tests/entry_smoke/test_service_contracts.py

## SQL

本契约未新增 SQL；具体外部边界见所列当前实现。

## Source

`tests/entry_smoke/test_service_contracts.py`。SQL 字段依据保留在上面的 SQL 契约中；没有真实 DDL 的部分不宣称完整表结构已核验。
