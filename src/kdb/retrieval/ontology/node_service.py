"""Fine-grained ontology node management, per-node auditing, and retrieval search service."""
from collections import OrderedDict
import logging
import re
from typing import Any, Dict, List, Optional, Sequence

from .errors import OntologyError, ONTOLOGY_BAD_REQUEST, ONTOLOGY_NOT_FOUND
from .node_repository import OntologyNodeRepository
from .nodes import (OntologyNodeRow, compute_vector_scores, embedding_model_id,
                    normalize_embedding_vector, normalize_parent_node_ids, normalize_scenes,
                    normalize_usages, rank_nodes_for_query, validate_single_node)
from .schema import (BUSINESS_NODE_TYPES, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, MAX_SEARCH_TOP_K,
                     NODE_TYPES, SCOPE_CODE_PATTERN, USAGE_VALUES)
from .service import _app, _require_client_for_app, _status, _value, describe_scope

logger = logging.getLogger(__name__)
_BUNDLE_VECTOR_CACHE: OrderedDict = OrderedDict()

NODE_META_FIELDS = (
    "node_id", "ontology_id", "client", "product", "app", "node_type", "node_key",
    "name", "alias_name", "description", "usages", "scenes", "parent_node_ids", "hierarchy_level",
    "content_hash", "status", "audit_status", "revision", "create_time", "update_time", "del_flag",
)


def _scope_code(value: Optional[str], field: str, location: str = "body") -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "请求参数不合法",
                            [{"path": location + "." + field, "reason": "invalid_type", "message": field + " 必须是字符串"}])
    cleaned = value.strip()
    if not re.fullmatch(SCOPE_CODE_PATTERN, cleaned):
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "请求参数不合法",
                            [{"path": location + "." + field, "reason": "invalid_pattern", "message": field + " 编码格式不合法"}])
    return cleaned


def _node_meta(row: OntologyNodeRow) -> Dict[str, Any]:
    return {key: getattr(row, key) for key in NODE_META_FIELDS}


def _node_full(row: OntologyNodeRow) -> Dict[str, Any]:
    out = _node_meta(row)
    out["data_json"] = row.data_json
    return out


class OntologyNodeService:
    def __init__(self, repo: OntologyNodeRepository, embedder: Any = None,
                 vector_cache: Optional[OrderedDict] = None):
        self.repo = repo
        self.embedder = embedder
        self._vector_cache = _BUNDLE_VECTOR_CACHE if vector_cache is None else vector_cache

    def get_node(self, node_id: str, include_deleted: bool = False,
                 audit_status: str = "approved", app: Optional[str] = None) -> Dict[str, Any]:
        _status(audit_status, "audit_status", "query", allow_all=True)
        expected_app = None if app is None else _app(app, location="body", allow_all=False)
        row = self.repo.select_node_by_id(node_id)
        if row is None or (row.del_flag and not include_deleted):
            raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体节点不存在或已删除")
        if expected_app is not None and row.app != expected_app:
            raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体节点不存在或已删除")
        if audit_status != "all" and row.audit_status != audit_status:
            raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "未找到符合审核状态的本体节点")
        return {"success": True, "message": "", "node": _node_full(row)}

    def list_nodes(self, client: Optional[str] = None, product: Optional[str] = None, app: Optional[str] = None,
                   ontology_id: Optional[str] = None, node_type: Optional[str] = None,
                   status: Optional[str] = None, audit_status: str = "approved",
                   usage: Optional[str] = None, scene: Optional[str] = None, q: Optional[str] = None,
                   min_level: Optional[int] = None, max_level: Optional[int] = None,
                   include_deleted: bool = False, include_document: bool = False,
                   page: int = 1, page_size: int = DEFAULT_PAGE_SIZE) -> Dict[str, Any]:
        if status is not None:
            _status(status, location="query")
        _status(audit_status, "audit_status", "query", allow_all=True)
        normalized_app = "" if app is None else _app(app, location="query", allow_all=True)
        if normalized_app not in ("", "all") and client == "":
            _require_client_for_app(normalized_app, client, location="query")
        if node_type is not None and node_type not in NODE_TYPES:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "node_type 必须是 %s" % "、".join(NODE_TYPES),
                                [{"path": "query.node_type", "reason": "invalid_enum_value", "message": "非法节点类型"}])
        if usage is not None and usage not in USAGE_VALUES:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "usage 必须是 %s" % "、".join(USAGE_VALUES),
                                [{"path": "query.usage", "reason": "invalid_enum_value", "message": "非法用途"}])
        if min_level is not None and max_level is not None and min_level > max_level:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "min_level 不能大于 max_level",
                                [{"path": "query.min_level", "reason": "invalid_range", "message": "层级范围非法"}])
        issues = []
        if type(page) is not int or page < 1:
            issues.append({"path": "query.page", "reason": "invalid_pagination", "message": "page 必须为正整数"})
        if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE:
            issues.append({"path": "query.page_size", "reason": "invalid_pagination",
                           "message": "page_size 必须为 1 至 %s 的整数" % MAX_PAGE_SIZE})
        if issues:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "请求参数不合法", issues)
        rows, total = self.repo.list_nodes(
            client=client, product=product, app=None if normalized_app == "all" else normalized_app,
            ontology_id=ontology_id, node_type=node_type, status=status,
            audit_status=None if audit_status == "all" else audit_status,
            usage=usage, scene=scene.strip() if scene else None, q=q.strip() if q else None,
            min_level=min_level, max_level=max_level,
            include_deleted=include_deleted, limit=page_size, offset=(page - 1) * page_size,
        )
        shape = _node_full if include_document else _node_meta
        return {"success": True, "message": "", "total": total, "page": page, "page_size": page_size,
                "items": [shape(r) for r in rows]}

    def upsert_node(self, body: Any) -> Dict[str, Any]:
        node_type = _value(body, "node_type")
        client = _scope_code(_value(body, "client", ""), "client")
        product = _scope_code(_value(body, "product", ""), "product")
        app = _app(_value(body, "app", "") or "", location="body", allow_all=False)
        _require_client_for_app(app, client, location="body")
        status = _value(body, "status")
        audit_status = _value(body, "audit_status")
        if status is not None:
            _status(status)
        if audit_status is not None:
            _status(audit_status, "audit_status")
        validated = validate_single_node(
            node_type, _value(body, "data_json"),
            usages=_value(body, "usages"), scenes=_value(body, "scenes"),
            parent_node_ids=_value(body, "parent_node_ids"),
        )
        node_id, _ = self.repo.upsert_node(
            validated, client=client, product=product, app=app,
            ontology_id=_value(body, "ontology_id"), node_id=_value(body, "node_id"),
            revision=_value(body, "revision"), status=status, audit_status=audit_status,
            ontology_name=_value(body, "ontology_name"),
        )
        row = self.repo.select_node_by_id(node_id)
        return {"success": True, "message": "", "node": _node_full(row)}

    def audit_nodes(self, body: Any) -> Dict[str, Any]:
        raw_items = _value(body, "items")
        if not isinstance(raw_items, list) or not 1 <= len(raw_items) <= 100:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "items 必须包含 1 至 100 条审核项",
                                [{"path": "body.items", "reason": "invalid_type", "message": "items 数量须在 1–100 之间"}])
        normalized: List[Dict[str, Any]] = []
        for i, item in enumerate(raw_items):
            status = _value(item, "status")
            audit_status = _value(item, "audit_status")
            raw_usages = _value(item, "usages")
            raw_scenes = _value(item, "scenes")
            raw_parents = _value(item, "parent_node_ids")
            if status is None and audit_status is None and raw_usages is None and raw_scenes is None and raw_parents is None:
                raise OntologyError(ONTOLOGY_BAD_REQUEST, 400,
                                    "每条审核项至少修改 status/audit_status/usages/scenes/parent_node_ids 之一",
                                    [{"path": "body.items[%s]" % i, "reason": "empty_update", "message": "更新项为空"}])
            if status is not None:
                _status(status, location="body.items[%s]" % i)
            if audit_status is not None:
                _status(audit_status, "audit_status", location="body.items[%s]" % i)
            entry: Dict[str, Any] = {
                "node_id": _value(item, "node_id"),
                "revision": _value(item, "revision"),
                "status": status,
                "audit_status": audit_status,
                "usages": normalize_usages("object_type", raw_usages, location="body.items[%s]" % i) if raw_usages is not None else None,
                "scenes": normalize_scenes(raw_scenes, location="body.items[%s]" % i) if raw_scenes is not None else None,
                "parent_node_ids": normalize_parent_node_ids(raw_parents, location="body.items[%s]" % i) if raw_parents is not None else None,
            }
            raw_app = _value(item, "app")
            if raw_app is not None:
                entry["app"] = _app(raw_app, location="body.items[%s]" % i, allow_all=False)
            normalized.append(entry)
        rows = self.repo.audit_nodes(normalized)
        return {"success": True, "message": "", "nodes": [_node_meta(r) for r in rows]}

    def delete_node(self, node_id: str, revision: Optional[int] = None,
                    app: Optional[str] = None, force: bool = False) -> Dict[str, Any]:
        expected_app = None if app is None else _app(app, location="body", allow_all=False)
        count, row = self.repo.delete_node(node_id, revision=revision, app=expected_app, force=bool(force))
        return {"success": True, "message": "" if count else "本体节点已删除",
                "deleted": True, "node": _node_meta(row)}

    def search_nodes(self, client: str = "", product: str = "", app: str = "", query: str = "",
                     name: Optional[str] = None, usage: Optional[str] = "retrieval",
                     usages: Optional[Sequence[str]] = None, scene: Optional[str] = None,
                     node_types: Optional[Sequence[str]] = None,
                     min_level: Optional[int] = None, max_level: Optional[int] = None,
                     top_k: int = 40, include_linked: bool = True,
                     if_none_match_version: Optional[str] = None) -> Dict[str, Any]:
        norm_client = _scope_code(client, "client")
        norm_product = _scope_code(product, "product")
        norm_app = _app(app or "", location="body", allow_all=False)
        _require_client_for_app(norm_app, norm_client, location="body")
        norm_usages: Optional[List[str]] = None
        if usages is not None:
            norm_usages = normalize_usages("object_type", usages, location="body")
        elif usage is not None:
            if usage not in USAGE_VALUES:
                raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "usage 必须是 %s" % "、".join(USAGE_VALUES),
                                    [{"path": "body.usage", "reason": "invalid_enum_value", "message": "非法用途"}])
            norm_usages = [usage]
        if node_types is not None:
            for i, nt in enumerate(node_types):
                if nt not in BUSINESS_NODE_TYPES:
                    raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "node_types 仅支持业务节点类型",
                                        [{"path": "body.node_types[%s]" % i, "reason": "invalid_enum_value",
                                          "message": "仅允许 %s" % "、".join(BUSINESS_NODE_TYPES)}])
        if min_level is not None and max_level is not None and min_level > max_level:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "min_level 不能大于 max_level",
                                [{"path": "body.min_level", "reason": "invalid_range", "message": "层级范围非法"}])
        if type(top_k) is not int or not 1 <= top_k <= MAX_SEARCH_TOP_K:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "top_k 必须为 1 至 %s 的整数" % MAX_SEARCH_TOP_K,
                                [{"path": "body.top_k", "reason": "invalid_pagination", "message": "top_k 越界"}])
        found = self.repo.select_scope_nodes(
            client=norm_client, product=norm_product, app=norm_app, name=name or None,
            usage=usage if usages is None else None, usages=norm_usages,
            scene=scene.strip() if scene else None, node_types=node_types,
            min_level=min_level, max_level=max_level,
            if_none_match_version=if_none_match_version.strip() if if_none_match_version else None,
        )
        rep = found["rep"]
        scope, fallback = describe_scope(rep, norm_client, norm_product, norm_app)
        if rep is None:
            return {
                "success": True, "message": "未找到匹配作用域的本体节点",
                "scope": scope, "fallback": fallback,
                "ontology_id": None, "bundle_version": None, "not_modified": False,
                "total_candidates": 0,
                "request": {"client": norm_client, "product": norm_product, "app": norm_app},
                "items": [],
            }
        if found["not_modified"]:
            return {
                "success": True, "message": "",
                "scope": scope, "fallback": fallback,
                "ontology_id": rep.ontology_id, "bundle_version": found["bundle_version"], "not_modified": True,
                "total_candidates": 0,
                "request": {"client": norm_client, "product": norm_product, "app": norm_app},
                "items": [],
            }
        filtered, all_approved = found["filtered"], found["all_approved"]
        vector_scores: Optional[Dict[str, float]] = None
        clean_query = (query or "").strip()
        if clean_query and filtered and self.embedder is not None:
            has_any_vector = any(n.embedding for n in filtered)
            if has_any_vector:
                try:
                    q_vec = normalize_embedding_vector(self.embedder.text2embedding(clean_query))
                    if q_vec is not None:
                        scores = compute_vector_scores(
                            q_vec, filtered, all_scope_nodes=all_approved,
                            bundle_version=found["bundle_version"],
                            model_id=embedding_model_id(self.embedder),
                            cache=self._vector_cache,
                        )
                        if scores:
                            vector_scores = scores
                except Exception:
                    logger.warning("ontology query embedding failed (fail-open to lexical)", exc_info=True)
        ranked = rank_nodes_for_query(
            filtered, query=query or "", top_k=top_k,
            include_linked=bool(include_linked), all_scope_nodes=all_approved,
            vector_scores=vector_scores,
        )
        return {
            "success": True, "message": "",
            "scope": scope, "fallback": fallback,
            "ontology_id": rep.ontology_id,
            "bundle_version": found["bundle_version"],
            "not_modified": False,
            "total_candidates": len(filtered),
            "request": {"client": norm_client, "product": norm_product, "app": norm_app},
            "items": ranked,
        }
