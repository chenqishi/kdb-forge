"""Seven complete-document use cases; no dependency on HTTP request models."""
import logging
import re
from typing import Any, Optional

from .errors import (OntologyError, ONTOLOGY_BAD_REQUEST, ONTOLOGY_NOT_FOUND,
                     ONTOLOGY_REVISION_CONFLICT, ONTOLOGY_SCOPE_IMMUTABLE)
from .node_repository import OntologyNodeRepository
from .repository import OntologyRepository
from .schema import (DEFAULT_PAGE_SIZE, DEFAULT_AUDIT_STATUS, DEFAULT_STATUS, MAX_PAGE_SIZE,
                     AUDIT_STATUS_VALUES, SCOPE_CODE_PATTERN, STATUS_VALUES, WARN_DOCUMENT_BYTES)
from .validation import document_size, validate_document

logger = logging.getLogger(__name__)
META_FIELDS = ("ontology_id", "client", "product", "app", "name", "status", "audit_status", "revision", "create_time", "update_time")
LIST_FIELDS = META_FIELDS + ("alias_name", "description")
OUTLINE_FIELDS = ("ontology_id", "client", "product", "app", "name", "status", "audit_status", "revision", "update_time")


def _value(body, name, default=None):
    return body.get(name, default) if isinstance(body, dict) else getattr(body, name, default)


def _status(value, field="status", location="body", allow_all=False):
    values = AUDIT_STATUS_VALUES if field == "audit_status" else STATUS_VALUES
    if allow_all:
        values += ("all",)
    if value not in values:
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "%s 必须是 %s" % (field, "、".join(values)),
                            [{"path": location + "." + field, "reason": "invalid_enum_value", "message": "非法状态"}])
    return value


def _app(value, location="body", allow_all=False):
    if not isinstance(value, str):
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "请求参数不合法",
                            [{"path": location + ".app", "reason": "invalid_type", "message": "app 必须是字符串"}])
    value = value.strip()
    if value == "all":
        if allow_all:
            return value
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "请求参数不合法",
                            [{"path": location + ".app", "reason": "invalid_enum_value", "message": "app 不能为 all"}])
    if not re.fullmatch(SCOPE_CODE_PATTERN, value):
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "请求参数不合法",
                            [{"path": location + ".app", "reason": "invalid_pattern", "message": "app 编码格式不合法"}])
    return value


def _require_client_for_app(app, client, location="body"):
    if app and not client:
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "指定 app 时 client 不能为空",
                            [{"path": location + ".client", "reason": "missing_required", "message": "app 非空时必须提供 client"}])


def _meta(row):
    result = {key: getattr(row, key) for key in META_FIELDS}
    result["document_bytes"] = document_size(row.data_json)
    return result


def _full(row):
    result = _meta(row)
    result.update(alias_name=row.alias_name, description=row.description, del_flag=row.del_flag, data_json=row.data_json)
    return result


def _outline(row):
    doc = row.data_json
    result = {key: getattr(row, key) for key in OUTLINE_FIELDS}
    result["outline"] = {
        "object_types": [{"name": node["name"], "description": node.get("description", ""),
                          "attribute_count": len(node["attributes"]),
                          "attribute_names": [attr["name"] for attr in node["attributes"]]} for node in doc["object_types"]],
        "counts": {**{key: len(doc.get(key, [])) for key in ("object_types", "relations", "value_sets", "rules", "terms")},
                   "attributes": sum(len(node["attributes"]) for node in doc["object_types"])},
    }
    return result


def describe_scope(row, req_client, req_product, req_app=""):
    if row is None:
        return "none", True
    if row.app:
        scope = "app_client_product" if row.product else "app_client"
    elif not row.client and not row.product:
        scope = "global"
    elif not row.client:
        scope = "industry"
    elif not row.product:
        scope = "client"
    else:
        scope = "client_product"
    return scope, not (row.client == req_client and row.product == req_product and row.app == req_app)


def _warn_size(ontology_id, size):
    if size > WARN_DOCUMENT_BYTES:
        logger.warning("ontology document above recommended size: ontology_id=%s bytes=%s", ontology_id, size)


class OntologyService:
    def __init__(self, repo: OntologyRepository, node_repo: Optional[OntologyNodeRepository] = None):
        self.repo = repo
        if node_repo is not None:
            self.node_repo = node_repo
        elif isinstance(repo, OntologyRepository):
            self.node_repo = OntologyNodeRepository(repo._connector)
        else:
            self.node_repo = None

    def _existing(self, ontology_id, include_deleted=False):
        row = self.repo.select_ontology_by_id(ontology_id)
        if row is None or (row.del_flag and not include_deleted):
            raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体不存在或已删除")
        return row

    def insert_ontology(self, body: Any) -> dict:
        raw_app = _value(body, "app")
        app = "" if raw_app is None else _app(raw_app, location="body", allow_all=False)
        status = _status(_value(body, "status") if _value(body, "status") is not None else DEFAULT_STATUS)
        audit_status = _status(_value(body, "audit_status") if _value(body, "audit_status") is not None
                                else DEFAULT_AUDIT_STATUS, "audit_status")
        vd = validate_document(_value(body, "data_json"))
        _require_client_for_app(app, vd.client, location="body")
        if self.node_repo is not None:
            ontology_id = self.node_repo.insert_bundle_document(vd, status, audit_status, app=app)
        else:
            ontology_id = self.repo.insert_ontology(vd, status, audit_status, app=app)
        _warn_size(ontology_id, vd.document_bytes)
        return {"success": True, "message": "", "ontology": _meta(self._existing(ontology_id))}

    def update_ontology(self, ontology_id: str, body: Any) -> dict:
        if not isinstance(body, dict):
            body = body.model_dump(exclude_unset=True)
        raw_app = _value(body, "app")
        requested_app = None if raw_app is None else _app(raw_app, location="body", allow_all=False)
        status, audit_status = _value(body, "status"), _value(body, "audit_status")
        has_document = "data_json" in body
        if not has_document and status is None and audit_status is None and requested_app is None:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "至少提供 data_json、status 或 audit_status",
                                [{"path": "body", "reason": "empty_update", "message": "更新内容不能为空"}])
        existing = self._existing(ontology_id)
        if status is not None:
            _status(status)
        if audit_status is not None:
            _status(audit_status, "audit_status")
        if has_document:
            vd = validate_document(body["data_json"])
            target_app = existing.app if requested_app is None else requested_app
            if (vd.client, vd.product, target_app) != (existing.client, existing.product, existing.app):
                raise OntologyError(ONTOLOGY_SCOPE_IMMUTABLE, 409, "作用域不可修改，请新建本体",
                                    [{"current": {"client": existing.client, "product": existing.product, "app": existing.app},
                                      "requested": {"client": vd.client, "product": vd.product, "app": target_app}}])
            next_status = status if status is not None else existing.status
            next_audit = audit_status if audit_status is not None else DEFAULT_AUDIT_STATUS
            if self.node_repo is not None:
                count = self.node_repo.replace_bundle_document(
                    ontology_id, _value(body, "revision"), vd, next_status, next_audit,
                    app=existing.app, explicit_audit_status=audit_status)
            else:
                count = self.repo.update_ontology_document(
                    ontology_id, _value(body, "revision"), vd, next_status, next_audit, app=existing.app)
        else:
            if requested_app is not None and requested_app != existing.app:
                raise OntologyError(ONTOLOGY_SCOPE_IMMUTABLE, 409, "作用域不可修改，请新建本体",
                                    [{"current": {"client": existing.client, "product": existing.product, "app": existing.app},
                                      "requested": {"client": existing.client, "product": existing.product, "app": requested_app}}])
            if status is None and audit_status is None:
                raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "至少提供 data_json、status 或 audit_status",
                                    [{"path": "body", "reason": "empty_update", "message": "更新内容不能为空"}])
            if self.node_repo is not None:
                count = self.node_repo.update_bundle_status(ontology_id, _value(body, "revision"), status, audit_status)
            else:
                count = self.repo.update_ontology_status(ontology_id, _value(body, "revision"), status, audit_status)
        if not count:
            self._raise_write_conflict(ontology_id)
        if has_document:
            _warn_size(ontology_id, vd.document_bytes)
        return {"success": True, "message": "", "ontology": _meta(self._existing(ontology_id))}

    def update_ontology_status(self, ontology_id: str, body: Any) -> dict:
        if _value(body, "audit_status") is not None:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "审核状态请通过 update_ontology 修改")
        payload = {"revision": _value(body, "revision"), "status": _status(_value(body, "status"))}
        if _value(body, "app") is not None:
            payload["app"] = _value(body, "app")
        return self.update_ontology(ontology_id, payload)

    def delete_ontology(self, ontology_id: str, revision: Optional[int] = None, app: Optional[str] = None) -> dict:
        expected_app = None if app is None else _app(app, location="body", allow_all=False)
        if self.node_repo is not None:
            count = self.node_repo.delete_bundle(ontology_id, revision, app=expected_app)
        else:
            count = self.repo.delete_ontology(ontology_id, revision, app=expected_app)
        row = self.repo.select_ontology_by_id(ontology_id)
        if row is None or (expected_app is not None and row.app != expected_app):
            raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体不存在或已删除")
        if not row.del_flag:
            self._raise_write_conflict(ontology_id)
        meta = _meta(row)
        meta["del_flag"] = 1
        return {"success": True, "message": "" if count else "本体已删除", "deleted": True, "ontology": meta}

    def get_ontology(self, ontology_id: str, view: str = "full", include_deleted: bool = False,
                     audit_status: str = "approved", app: Optional[str] = None) -> dict:
        if view not in ("full", "document", "outline"):
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "view 必须是 full、document 或 outline")
        _status(audit_status, "audit_status", "query", allow_all=True)
        expected_app = None if app is None else _app(app, location="body", allow_all=False)
        row = self._existing(ontology_id, include_deleted)
        if expected_app is not None and row.app != expected_app:
            raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体不存在或已删除")
        if audit_status != "all" and row.audit_status != audit_status:
            raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "未找到符合审核状态的本体")
        if view == "document":
            return {"success": True, "message": "", "ontology_id": row.ontology_id, "app": row.app,
                    "status": row.status, "audit_status": row.audit_status,
                    "revision": row.revision, "document": row.data_json}
        return {"success": True, "message": "", "ontology": _full(row) if view == "full" else _outline(row)}

    def list_ontologies(self, client=None, product=None, status=None, q=None, deep=False,
             include_deleted=False, page=1, page_size=DEFAULT_PAGE_SIZE, audit_status="approved",
             app=None) -> dict:
        if status is not None:
            _status(status, location="query")
        _status(audit_status, "audit_status", "query", allow_all=True)
        normalized_app = "" if app is None else _app(app, location="query", allow_all=True)
        if normalized_app not in ("", "all") and client == "":
            _require_client_for_app(normalized_app, client, location="query")
        issues = []
        if type(page) is not int or page < 1:
            issues.append({"path": "query.page", "reason": "invalid_pagination", "message": "page 必须为正整数"})
        if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE:
            issues.append({"path": "query.page_size", "reason": "invalid_pagination",
                           "message": "page_size 必须为 1 至 %s 的整数" % MAX_PAGE_SIZE})
        if issues:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "请求参数不合法", issues)
        rows, total = self.repo.list_ontologies(client=client, product=product, status=status, q=q, deep=deep,
                                    include_deleted=include_deleted, limit=page_size, offset=(page - 1) * page_size,
                                    audit_status=None if audit_status == "all" else audit_status,
                                    app=None if normalized_app == "all" else normalized_app)
        return {"success": True, "message": "", "total": total, "page": page, "page_size": page_size,
                "items": [{key: getattr(row, key) for key in LIST_FIELDS} for row in rows]}

    def select_ontology(self, client: str = "", product: str = "", name: Optional[str] = None,
                include_document: bool = True, app: str = "") -> dict:
        normalized_app = "" if app is None else _app(app, location="body", allow_all=False)
        _require_client_for_app(normalized_app, client, location="body")
        row = self.repo.select_ontology(client, product, name or None, app=normalized_app)
        scope, fallback = describe_scope(row, client, product, normalized_app)
        ontology = None
        if row is not None:
            ontology = _outline(row)
            if include_document:
                ontology.pop("outline")
                ontology["data_json"] = row.data_json
        return {"success": True, "message": "" if row else "未找到匹配作用域的本体", "scope": scope,
                "fallback": fallback, "request": {"client": client, "product": product, "app": normalized_app},
                "ontology": ontology}

    def _raise_write_conflict(self, ontology_id: str) -> None:
        row = self.repo.select_ontology_by_id(ontology_id)
        if row is None or row.del_flag:
            raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体不存在或已删除")
        raise OntologyError(ONTOLOGY_REVISION_CONFLICT, 409, "revision 不一致，请重新读取当前版本",
                            [{"current_revision": row.revision}])
