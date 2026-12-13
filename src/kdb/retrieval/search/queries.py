from typing import Any
from typing import Dict
from typing import List
from typing import Optional
from typing import Union

def search_data(self, query: Dict[str, Any],
               size: Optional[int] = None, index_names: Optional[Union[str, List[str]]] = None) -> List[Dict[str, Any]]:
    """
    搜索数据
    Args:
        query: 查询条件
        size: 返回结果数量限制
    Returns:
        List[Dict]: 搜索结果列表
    """
    return self.engine.search(query, size, index_names=index_names)


def get_data_by_id(self, data_id: str) -> Optional[Dict[str, Any]]:
    """
    根据ID获取数据
    Args:
        data_id: 数据ID
    Returns:
        Optional[Dict]: 数据内容，不存在则返回None
    """
    return self.engine.get(data_id)


def _build_ontology_anchored_query(query: str, constraint: Dict[str, Any]) -> str:
    """将本体主名称与前 2 个去重别名拼接到查询文本前，用于短语硬过滤不足时的锚定降级。"""
    anchors: List[str] = []
    seen = set()
    name = str(constraint.get("name") or "").strip()
    if name:
        anchors.append(name)
        seen.add(name.casefold())
    extra_added = 0
    for raw in constraint.get("terms") or []:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            anchors.append(cleaned)
            extra_added += 1
            if extra_added >= 2:
                break
    return " ".join(anchors + [query]) if anchors else query


def search_data_by_query(
    self, query: str, index_names: str = None, condition_dicts: List[Dict[str, Any]] = None,
    size: int = 10, search_type: str = 'qa', data_type: str = 'text', use_synonyms=False,
    exclude_condition_dicts: Optional[List[Dict[str, Any]]] = None,
    ontology_constraint: Optional[Dict[str, Any]] = None,
):
    """
    根据query和attribute_dict搜索数据
    Args:
        query: 查询文本
        condition_dicts: 命中任一组即可召回
        exclude_condition_dicts: 命中任一组即排除
        ontology_constraint: 可选本体短语过滤约束（不足 min_hits_fallback 时自动降级为本体锚定查询）
    Returns:
        List[Dict]: 搜索结果列表
    """

    query_embedding = self.embedding_tools.text2embedding(query)
    search_query = {
        "query": query,
        "vector": {"value": query_embedding},
    }
    if index_names:
        index_names = index_names.split(',')
    if not condition_dicts:
        condition_dicts = []
        condition_dicts.append({'quality_level': ['high'], 'data_type': ['qa']})
        condition_dicts.append({'audit_result': [1, 2], 'data_type': ['qa']})
    search_query['attribute'] = [
        group if 'audit_result' in group else {**group, 'audit_result': [1, 2, -1]}
        for group in condition_dicts
    ]
    if exclude_condition_dicts:
        search_query['exclude_condition_dicts'] = exclude_condition_dicts
    if ontology_constraint:
        search_query['ontology_constraint'] = ontology_constraint
    # size*2 是候选总预算：legacy 模式每索引取这么多；dual 模式每索引每路各取一半，合计不变
    candidate_docs, total_num = self.engine.search_multi(search_query, index_names=index_names, size=size * 2)
    effective_query = query
    effective_embedding = query_embedding
    if ontology_constraint:
        min_hits_fallback = int(ontology_constraint.get('min_hits_fallback', 1))
        if min_hits_fallback > 0 and len(candidate_docs) < min_hits_fallback:
            anchored_query = _build_ontology_anchored_query(query, ontology_constraint)
            anchored_embedding = self.embedding_tools.text2embedding(anchored_query)
            fallback_query = {
                key: value for key, value in search_query.items() if key != 'ontology_constraint'
            }
            fallback_query['query'] = anchored_query
            fallback_query['vector'] = {"value": anchored_embedding}
            fallback_docs, fallback_total = self.engine.search_multi(
                fallback_query, index_names=index_names, size=size * 2
            )
            seen_ids = {str(doc.get('_id') or doc.get('id') or '') for doc in candidate_docs}
            seen_ids.discard('')
            merged = list(candidate_docs)
            for doc in fallback_docs:
                doc_id = str(doc.get('_id') or doc.get('id') or '')
                if not doc_id or doc_id not in seen_ids:
                    if doc_id:
                        seen_ids.add(doc_id)
                    merged.append(doc)
            candidate_docs = merged
            total_num = max(total_num, fallback_total)
            effective_query = anchored_query
            effective_embedding = anchored_embedding
    #logger.info(f"搜索结果数量: {len(candidate_docs)}")
    for doc in candidate_docs:
        doc['similarity'] = self._cal_similarity(
            effective_query, effective_embedding, doc,
            search_type=search_type, data_type=data_type, use_synonyms=use_synonyms,
        )
        self.render_multimodal_urls(doc)
    #candidate_docs.sort(key=lambda x: x['similarity'], reverse=True)
    return candidate_docs, total_num
