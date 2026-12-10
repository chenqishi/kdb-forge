# kdb.retrieval.ontology.node_service

## Signature

`OntologyNodeService(repo: OntologyNodeRepository)`：
- `get_node(node_id, include_deleted=False, audit_status="approved", app=None)`
- `list_nodes(client=None, product=None, app=None, ontology_id=None, node_type=None, status=None, audit_status="approved", usage=None, scene=None, q=None, include_deleted=False, page=1, page_size=100)`
- `upsert_node(body)` / `audit_nodes(body)` / `delete_node(node_id, revision=None, app=None, force=False)`
- `search_nodes(client="", product="", app="", query="", name=None, usage="retrieval", scene=None, node_types=None, top_k=40, include_linked=True)`

## Inputs

- 节点 ID、作用域参数、单节点内容/用途/场景、批量审核项及检索问句。

## Outputs

- 标准化成功响应字典；非法参数抛 400 `ONTOLOGY_BAD_REQUEST`，不存在抛 404，版本/命名/依赖冲突抛 409，节点校验失败抛 422。

## SQL

经 `OntologyNodeRepository` 访问 `dops_ontology_node` 并在同事务汇总 `dops_ontology`。

## Source

`src/kdb/retrieval/ontology/node_service.py`
