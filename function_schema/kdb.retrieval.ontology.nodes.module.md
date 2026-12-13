# kdb.retrieval.ontology.nodes

## Signature

- `make_node_key(node_type: str, name: str) -> str`
- `compute_content_hash(data_json: Dict[str, Any]) -> str`
- `validate_single_node(node_type: str, raw_data: Any, usages=None, scenes=None, parent_node_ids=None) -> ValidatedNode`
- `compute_hierarchy_levels(nodes: Sequence[OntologyNodeRow]) -> Dict[str, int]`
- `decompose_document(doc: Dict[str, Any], ontology_id: str, app="", status="active", audit_status="pending") -> List[Dict[str, Any]]`
- `aggregate_legacy_document(nodes: Sequence[OntologyNodeRow]) -> Optional[AggregatedLegacyRow]`
- `embedding_model_id(embedder)` / `build_node_embedding_text(...)` / `normalize_embedding_vector(vector)` / `normalize_and_pack_embedding(vector)` / `unpack_embedding(blob, expected_dim=None)` / `compute_vector_scores(query_vec, candidates, all_scope_nodes=None, bundle_version=None, model_id=None, cache=None)`
- `rank_nodes_for_query(candidates, query="", top_k=40, include_linked=True, all_scope_nodes=None, vector_scores=None) -> List[Dict[str, Any]]`

## Inputs

- 经校验的整篇 `OntologyDocument` 或单节点 `node_type`/`data_json`/`usages`/`scenes`；或 `dops_ontology_node` 的 `OntologyNodeRow` 列表及检索问句。

## Outputs

- 纯内存转换/校验/聚合/排序结果，无外部 IO；`aggregate_legacy_document` 在 `manifest` 启用且过审并存在闭合已过审 `object_type` 时输出干净的已过审闭合子集，否则输出完整未删草稿。

## SQL

无 SQL。

## Source

`src/kdb/retrieval/ontology/nodes.py`
