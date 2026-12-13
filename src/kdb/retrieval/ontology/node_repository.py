"""Single-source-of-truth MySQL repository for dops_ontology_node with atomic legacy materialization."""
import logging
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
from uuid import uuid4

from .errors import (OntologyError, ONTOLOGY_BAD_REQUEST, ONTOLOGY_DB_UNAVAILABLE,
                     ONTOLOGY_INTERNAL_ERROR, ONTOLOGY_NAME_CONFLICT, ONTOLOGY_NODE_DEPENDENCY,
                     ONTOLOGY_NOT_FOUND, ONTOLOGY_REVISION_CONFLICT, ONTOLOGY_SCOPE_IMMUTABLE,
                     ONTOLOGY_VALIDATION_FAILED)
from .nodes import (ManifestData, OntologyNodeRow, ValidatedNode, aggregate_legacy_document,
                    build_node_embedding_text, compute_content_hash, compute_hierarchy_levels,
                    decompose_document, embedding_model_id, normalize_and_pack_embedding,
                    referenced_node_keys, validate_single_node)
from .repository import (TABLE as LEGACY_TABLE, _db_error, _load_json, escape_like, fmt_dt, get_connector)
from .schema import (BUSINESS_NODE_TYPES, DEFAULT_AUDIT_STATUS, DEFAULT_PAGE_SIZE, DEFAULT_STATUS,
                     DEFAULT_USAGES_BY_NODE_TYPE, MANIFEST_NODE_KEY, NODE_TABLE_NAME, SCHEMA_VERSION)
from .validation import ValidatedDocument, compact_json, nfkc_casefold, validate_document

logger = logging.getLogger(__name__)
NODE_TABLE = "`%s`" % NODE_TABLE_NAME
EMBEDDING_BATCH_SIZE = 10
NODE_COLUMNS = (
    "`id`, `node_id`, `ontology_id`, `client`, `product`, `app`, `node_type`, `node_key`, "
    "`name`, `alias_name`, `description`, `data_json`, `usages`, `scenes`, `parent_node_ids`, "
    "`hierarchy_level`, `content_hash`, `embedding`, `embedding_model`, `embedding_content_hash`, "
    "`status`, `audit_status`, `revision`, `create_time`, `update_time`, `del_flag`"
)


def _to_bytes(value: Any) -> Optional[bytes]:
    if value is None:
        return None
    if isinstance(value, (bytearray, memoryview)):
        return bytes(value)
    return value if isinstance(value, bytes) else None


def to_node_row(raw: Dict[str, Any]) -> OntologyNodeRow:
    return OntologyNodeRow(
        id=int(raw.get("id", 0)),
        node_id=raw["node_id"],
        ontology_id=raw["ontology_id"],
        client=raw["client"] or "",
        product=raw["product"] or "",
        app=raw["app"] or "",
        node_type=raw["node_type"],
        node_key=raw["node_key"],
        name=raw["name"],
        alias_name=_load_json(raw["alias_name"], []),
        description=raw["description"] or "",
        data_json=_load_json(raw["data_json"], {}),
        usages=_load_json(raw["usages"], []),
        scenes=_load_json(raw["scenes"], []),
        parent_node_ids=_load_json(raw.get("parent_node_ids"), []),
        hierarchy_level=int(raw.get("hierarchy_level", 0) or 0),
        content_hash=raw["content_hash"],
        embedding=_to_bytes(raw.get("embedding")),
        embedding_model=raw.get("embedding_model") or "",
        embedding_content_hash=raw.get("embedding_content_hash") or "",
        status=raw["status"],
        audit_status=raw["audit_status"],
        revision=int(raw["revision"]),
        create_time=fmt_dt(raw["create_time"]),
        update_time=fmt_dt(raw["update_time"]),
        del_flag=int(raw.get("del_flag", 0)),
    )


class OntologyNodeRepository:
    """Owns all writes on dops_ontology_node and materializes dops_ontology in the same transaction."""

    def __init__(self, connector=None, embedder: Any = None):
        self._connector = connector
        self._embedder = embedder

    def _needs_embedding(self, embedding: Optional[bytes], model: str, emb_hash: str,
                         content_hash: str, node_type: str) -> bool:
        if node_type == "manifest" or self._embedder is None:
            return False
        return (not embedding) or (emb_hash != content_hash) or (model != embedding_model_id(self._embedder))

    def _compute_embeddings_for_specs(self, specs: Sequence[Dict[str, Any]]) -> Dict[str, Tuple[Optional[bytes], str, str]]:
        """Compute L2-normalized float32 embeddings in <=10 batches outside DB locks; fail-open to NULL."""
        if self._embedder is None:
            return {}
        todo = [s for s in specs if s.get("node_type") != "manifest"]
        if not todo:
            return {}
        model_id = embedding_model_id(self._embedder)
        result: Dict[str, Tuple[Optional[bytes], str, str]] = {}
        for start in range(0, len(todo), EMBEDDING_BATCH_SIZE):
            chunk = todo[start:start + EMBEDDING_BATCH_SIZE]
            texts = [
                build_node_embedding_text(
                    s["node_type"], s["name"], s.get("alias_name", []),
                    s.get("description", ""), s.get("data_json", {}),
                )
                for s in chunk
            ]
            try:
                raw_vecs = self._embedder.text2embedding(texts[0] if len(texts) == 1 else texts)
                vec_list = [raw_vecs] if len(texts) == 1 else list(raw_vecs)
                for spec, vec in zip(chunk, vec_list):
                    packed = normalize_and_pack_embedding(vec)
                    if packed is not None:
                        result[spec["node_key"]] = (packed, model_id, spec["content_hash"])
                    else:
                        result[spec["node_key"]] = (None, "", "")
            except Exception:
                logger.warning("ontology node embedding batch failed (fail-open to NULL): count=%s",
                               len(chunk), exc_info=True)
                for spec in chunk:
                    result[spec["node_key"]] = (None, "", "")
        return result

    def _run(self, fn, write: bool = False):
        conn = cursor = None
        try:
            connector = self._connector or get_connector()
            conn = connector.get_connection()
            if conn is None:
                raise OntologyError(ONTOLOGY_DB_UNAVAILABLE, 503, "数据库连接不可用")
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SET NAMES utf8mb4")
            if write:
                conn.start_transaction(isolation_level="REPEATABLE READ")
            result = fn(cursor)
            if write:
                conn.commit()
            return result
        except Exception:
            if conn is not None and write:
                try:
                    conn.rollback()
                except Exception:
                    logger.warning("ontology node rollback failed", exc_info=True)
            raise
        finally:
            for resource in (cursor, conn):
                if resource is not None:
                    try:
                        resource.close()
                    except Exception:
                        logger.warning("ontology node connection cleanup failed", exc_info=True)

    def _tx(self, fn):
        for attempt in range(2):
            try:
                return self._run(fn, write=True)
            except OntologyError:
                raise
            except Exception as exc:
                if getattr(exc, "errno", None) == 1213 and attempt == 0:
                    continue
                raise _db_error(exc) from exc

    def _read_call(self, fn):
        try:
            return self._run(fn)
        except OntologyError:
            raise
        except Exception as exc:
            raise _db_error(exc) from exc

    def _read(self, sql: str, params: tuple) -> List[Dict[str, Any]]:
        def read(cursor):
            cursor.execute(sql, params)
            return list(cursor.fetchall())
        return self._read_call(read)

    # ------------------------------------------------------------------
    # Internal helpers inside an open write transaction
    # ------------------------------------------------------------------
    def _load_bundle_nodes_for_update(self, cursor, ontology_id: str, include_deleted: bool = False) -> List[OntologyNodeRow]:
        sql = "SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE + " WHERE `ontology_id` = %s"
        if not include_deleted:
            sql += " AND `del_flag` = 0"
        sql += " ORDER BY `id` ASC FOR UPDATE"
        cursor.execute(sql, (ontology_id,))
        return [to_node_row(r) for r in cursor.fetchall()]

    def _check_bundle_name(self, cursor, client: str, product: str, app: str, name: str, exclude_oid: Optional[str] = None):
        # Check manifest rows in SSOT node table first.
        sql = ("SELECT `ontology_id`, `status`, `audit_status`, `revision` FROM " + NODE_TABLE +
               " WHERE `node_type` = 'manifest' AND `client` = %s AND `product` = %s AND `app` = %s "
               "AND `name` = %s AND `del_flag` = 0")
        params: List[Any] = [client, product, app, name]
        if exclude_oid is not None:
            sql += " AND `ontology_id` <> %s"
            params.append(exclude_oid)
        cursor.execute(sql + " FOR UPDATE", tuple(params))
        rows = cursor.fetchall()
        if not rows:
            # Transition safety: also guard against unbackfilled legacy rows.
            lsql = ("SELECT `ontology_id`, `status`, `audit_status`, `revision` FROM " + LEGACY_TABLE +
                    " WHERE `client` = %s AND `product` = %s AND `app` = %s AND `name` = %s AND `del_flag` = 0")
            lparams: List[Any] = [client, product, app, name]
            if exclude_oid is not None:
                lsql += " AND `ontology_id` <> %s"
                lparams.append(exclude_oid)
            cursor.execute(lsql + " FOR UPDATE", tuple(lparams))
            rows = cursor.fetchall()
        if rows:
            existing = rows[0]
            raise OntologyError(ONTOLOGY_NAME_CONFLICT, 409, "同一业务键已存在本体",
                                [{"existing_ontology_id": existing["ontology_id"],
                                  "status": existing["status"], "audit_status": existing["audit_status"],
                                  "revision": int(existing["revision"])}])

    def _insert_node_row(self, cursor, spec: Dict[str, Any]) -> str:
        for attempt in range(2):
            node_id = uuid4().hex
            try:
                cursor.execute(
                    "INSERT INTO " + NODE_TABLE + " (`node_id`, `ontology_id`, `client`, `product`, `app`, "
                    "`node_type`, `node_key`, `name`, `alias_name`, `description`, `data_json`, `usages`, "
                    "`scenes`, `parent_node_ids`, `hierarchy_level`, `content_hash`, `embedding`, "
                    "`embedding_model`, `embedding_content_hash`, `status`, `audit_status`, `del_flag`) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (node_id, spec["ontology_id"], spec["client"], spec["product"], spec["app"],
                     spec["node_type"], spec["node_key"], spec["name"], compact_json(spec["alias_name"]),
                     spec["description"], compact_json(spec["data_json"]), compact_json(spec["usages"]),
                     compact_json(spec["scenes"]), compact_json(spec.get("parent_node_ids", [])),
                     int(spec.get("hierarchy_level", 0)), spec["content_hash"],
                     spec.get("embedding"), spec.get("embedding_model", ""), spec.get("embedding_content_hash", ""),
                     spec["status"], spec["audit_status"], int(spec.get("del_flag", 0))))
                return node_id
            except Exception as exc:
                if getattr(exc, "errno", None) == 1062 and attempt == 0:
                    continue
                raise
        raise OntologyError(ONTOLOGY_INTERNAL_ERROR, 500, "生成节点标识失败")

    def _recompute_bundle_levels(self, cursor, nodes: Sequence[OntologyNodeRow]) -> int:
        """Persist only changed hierarchy_level values in one batched CASE UPDATE."""
        levels = compute_hierarchy_levels(nodes)
        changed = [(n.node_id, levels[n.node_id]) for n in nodes
                   if not n.del_flag and n.node_id in levels and levels[n.node_id] != n.hierarchy_level]
        if not changed:
            return 0
        cases = " ".join("WHEN %s THEN %s" for _ in changed)
        in_clause = ",".join("%s" for _ in changed)
        params: List[Any] = []
        for nid, lvl in changed:
            params.extend((nid, lvl))
        params.extend(nid for nid, _ in changed)
        cursor.execute(
            "UPDATE " + NODE_TABLE + " SET `hierarchy_level` = CASE `node_id` " + cases +
            " END WHERE `node_id` IN (" + in_clause + ") AND `del_flag` = 0",
            tuple(params))
        return len(changed)

    def _materialize_legacy_row(self, cursor, ontology_id: str,
                                expected_legacy_revision: Optional[int] = None) -> int:
        """Recompute shortest-path hierarchy levels and aggregate dops_ontology_node into dops_ontology."""
        nodes = self._load_bundle_nodes_for_update(cursor, ontology_id, include_deleted=False)
        if nodes:
            self._recompute_bundle_levels(cursor, nodes)
        agg = aggregate_legacy_document(nodes)
        cursor.execute("SELECT `ontology_id`, `revision`, `del_flag` FROM " + LEGACY_TABLE +
                       " WHERE `ontology_id` = %s FOR UPDATE", (ontology_id,))
        existing = cursor.fetchone()
        if agg is None:
            if existing is None or int(existing["del_flag"]) == 1:
                return 0
            if expected_legacy_revision is not None and int(existing["revision"]) != expected_legacy_revision:
                return 0
            cursor.execute(
                "UPDATE " + LEGACY_TABLE + " SET `del_flag` = 1, `revision` = `revision` + 1, "
                "`update_time` = CURRENT_TIMESTAMP(3) WHERE `ontology_id` = %s AND `del_flag` = 0",
                (ontology_id,))
            return cursor.rowcount
        if existing is None:
            cursor.execute(
                "INSERT INTO " + LEGACY_TABLE + " (`ontology_id`, `client`, `product`, `app`, `name`, "
                "`alias_name`, `description`, `data_json`, `status`, `audit_status`) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (agg.ontology_id, agg.client, agg.product, agg.app, agg.name, compact_json(agg.alias_name),
                 agg.description, compact_json(agg.data_json), agg.status, agg.audit_status))
            return 1
        sql = ("UPDATE " + LEGACY_TABLE + " SET `name` = %s, `alias_name` = %s, `description` = %s, "
               "`data_json` = %s, `status` = %s, `audit_status` = %s, `del_flag` = 0, "
               "`revision` = `revision` + 1, `update_time` = CURRENT_TIMESTAMP(3) WHERE `ontology_id` = %s")
        params: List[Any] = [agg.name, compact_json(agg.alias_name), agg.description,
                             compact_json(agg.data_json), agg.status, agg.audit_status, ontology_id]
        if expected_legacy_revision is not None:
            sql += " AND `revision` = %s AND `del_flag` = 0"
            params.append(expected_legacy_revision)
        cursor.execute(sql, tuple(params))
        return cursor.rowcount

    def _validate_node_refs_in_bundle(self, node: ValidatedNode, siblings: Sequence[OntologyNodeRow],
                                      exclude_node_id: Optional[str] = None) -> None:
        if node.node_type == "manifest":
            return
        pool = [s for s in siblings if not s.del_flag and s.node_id != exclude_node_id]
        classes = {nfkc_casefold(s.name) for s in pool if s.node_type == "object_type"}
        enums = {nfkc_casefold(s.name) for s in pool if s.node_type == "value_set"}
        attrs = {(nfkc_casefold(s.name), nfkc_casefold(a["name"]))
                 for s in pool if s.node_type == "object_type" for a in s.data_json.get("attributes", [])}
        values = {(nfkc_casefold(s.name), nfkc_casefold(v["value"]))
                  for s in pool if s.node_type == "value_set" for v in s.data_json.get("values", [])}
        if node.node_type == "object_type":
            classes.add(nfkc_casefold(node.name))
            for a in node.data_json.get("attributes", []):
                attrs.add((nfkc_casefold(node.name), nfkc_casefold(a["name"])))
        elif node.node_type == "value_set":
            enums.add(nfkc_casefold(node.name))
            for v in node.data_json.get("values", []):
                values.add((nfkc_casefold(node.name), nfkc_casefold(v["value"])))
        issues = []
        d = node.data_json
        if node.node_type == "object_type":
            for j, a in enumerate(d.get("attributes", [])):
                if a.get("ref") and nfkc_casefold(a["ref"]) not in classes:
                    issues.append({"path": "attributes[%s].ref" % j, "reason": "unresolved_reference",
                                   "message": "引用对象不存在：%s" % a["ref"]})
                if a.get("value_set") and nfkc_casefold(a["value_set"]) not in enums:
                    issues.append({"path": "attributes[%s].value_set" % j, "reason": "unresolved_reference",
                                   "message": "引用枚举集不存在：%s" % a["value_set"]})
        elif node.node_type == "relation":
            for f in ("subject", "object"):
                if nfkc_casefold(d[f]) not in classes:
                    issues.append({"path": f, "reason": "unresolved_reference", "message": "引用对象不存在：%s" % d[f]})
        elif node.node_type == "rule":
            for j, target in enumerate(d.get("applies_to", [])):
                if nfkc_casefold(target) not in classes:
                    issues.append({"path": "applies_to[%s]" % j, "reason": "unresolved_reference",
                                   "message": "引用对象不存在：%s" % target})
        elif node.node_type == "term" and d.get("refers_to"):
            ref = d["refers_to"]
            folded = nfkc_casefold(ref)
            found = folded in classes or folded in enums
            if "." in ref:
                pair = tuple(nfkc_casefold(s) for s in ref.split(".", 1))
                found = found or pair in attrs or pair in values
            if not found:
                issues.append({"path": "refers_to", "reason": "unresolved_reference",
                               "message": "引用目标不存在：%s" % ref})
        if issues:
            raise OntologyError(ONTOLOGY_VALIDATION_FAILED, 422, "节点跨引用校验未通过：%s 处错误" % len(issues), issues)

    # ------------------------------------------------------------------
    # Converged whole-document write methods (called by legacy endpoints)
    # ------------------------------------------------------------------
    def insert_bundle_document(self, vd: ValidatedDocument, status: str,
                               audit_status: str = DEFAULT_AUDIT_STATUS, app: str = "") -> str:
        emb_map: Dict[str, Tuple[Optional[bytes], str, str]] = {}
        if self._embedder is not None:
            preview = decompose_document(vd.document, "0" * 32, app=app, status=status, audit_status=audit_status)
            emb_map = self._compute_embeddings_for_specs(preview)

        def insert(cursor):
            self._check_bundle_name(cursor, vd.client, vd.product, app, vd.name)
            for attempt in range(2):
                ontology_id = uuid4().hex
                try:
                    specs = decompose_document(vd.document, ontology_id, app=app,
                                               status=status, audit_status=audit_status)
                    for spec in specs:
                        if spec["node_key"] in emb_map:
                            spec["embedding"], spec["embedding_model"], spec["embedding_content_hash"] = emb_map[spec["node_key"]]
                        self._insert_node_row(cursor, spec)
                    self._materialize_legacy_row(cursor, ontology_id)
                    return ontology_id
                except Exception as exc:
                    if getattr(exc, "errno", None) == 1062 and attempt == 0:
                        continue
                    raise
            raise OntologyError(ONTOLOGY_INTERNAL_ERROR, 500, "生成本体标识失败")
        return self._tx(insert)

    def replace_bundle_document(self, ontology_id: str, revision: int, vd: ValidatedDocument, status: str,
                                audit_status: str = DEFAULT_AUDIT_STATUS, app: str = "",
                                explicit_audit_status: Optional[str] = None) -> int:
        emb_map: Dict[str, Tuple[Optional[bytes], str, str]] = {}
        if self._embedder is not None:
            pre_nodes = self.list_nodes_by_ontology_id(ontology_id, include_deleted=False)
            pre_by_key = {n.node_key: n for n in pre_nodes}
            pre_desired = decompose_document(vd.document, ontology_id, app=app, status=status, audit_status=audit_status)
            to_embed = []
            for spec in pre_desired:
                cur = pre_by_key.get(spec["node_key"])
                if cur is None or self._needs_embedding(cur.embedding, cur.embedding_model, cur.embedding_content_hash,
                                                        spec["content_hash"], spec["node_type"]):
                    to_embed.append(spec)
            emb_map = self._compute_embeddings_for_specs(to_embed)

        def replace(cursor):
            cursor.execute("SELECT `ontology_id`, `client`, `product`, `app`, `revision`, `del_flag` FROM " +
                           LEGACY_TABLE + " WHERE `ontology_id` = %s FOR UPDATE", (ontology_id,))
            legacy = cursor.fetchone()
            if legacy is None or int(legacy["del_flag"]) == 1 or int(legacy["revision"]) != revision:
                return 0
            self._check_bundle_name(cursor, vd.client, vd.product, app, vd.name, exclude_oid=ontology_id)
            existing_nodes = self._load_bundle_nodes_for_update(cursor, ontology_id, include_deleted=False)
            by_key = {n.node_key: n for n in existing_nodes}
            desired = decompose_document(vd.document, ontology_id, app=app, status=status, audit_status=audit_status)
            desired_keys = {spec["node_key"] for spec in desired}
            # Soft-delete removed nodes.
            for node in existing_nodes:
                if node.node_key not in desired_keys:
                    cursor.execute(
                        "UPDATE " + NODE_TABLE + " SET `del_flag` = 1, `revision` = `revision` + 1, "
                        "`update_time` = CURRENT_TIMESTAMP(3) WHERE `node_id` = %s AND `del_flag` = 0",
                        (node.node_id,))
            # Diff-upsert desired nodes without invalidating unchanged approved nodes.
            for spec in desired:
                cur_node = by_key.get(spec["node_key"])
                if cur_node is None:
                    if spec["node_key"] in emb_map:
                        spec["embedding"], spec["embedding_model"], spec["embedding_content_hash"] = emb_map[spec["node_key"]]
                    self._insert_node_row(cursor, spec)
                    continue
                if spec["node_type"] == "manifest":
                    target_audit = explicit_audit_status if explicit_audit_status is not None else audit_status
                    cursor.execute(
                        "UPDATE " + NODE_TABLE + " SET `name` = %s, `alias_name` = %s, `description` = %s, "
                        "`data_json` = %s, `content_hash` = %s, `status` = %s, `audit_status` = %s, "
                        "`revision` = `revision` + 1, `update_time` = CURRENT_TIMESTAMP(3) WHERE `node_id` = %s",
                        (spec["name"], compact_json(spec["alias_name"]), spec["description"],
                         compact_json(spec["data_json"]), spec["content_hash"], status, target_audit, cur_node.node_id))
                elif cur_node.content_hash == spec["content_hash"]:
                    # Preserve per-node audit_status/usages/scenes when content did not change.
                    next_audit = explicit_audit_status if explicit_audit_status is not None else cur_node.audit_status
                    emb_tuple = emb_map.get(spec["node_key"])
                    if cur_node.status != status or cur_node.audit_status != next_audit:
                        if emb_tuple is not None and emb_tuple[0] is not None:
                            cursor.execute(
                                "UPDATE " + NODE_TABLE + " SET `status` = %s, `audit_status` = %s, "
                                "`embedding` = %s, `embedding_model` = %s, `embedding_content_hash` = %s, "
                                "`revision` = `revision` + 1, `update_time` = CURRENT_TIMESTAMP(3) WHERE `node_id` = %s",
                                (status, next_audit, emb_tuple[0], emb_tuple[1], emb_tuple[2], cur_node.node_id))
                        else:
                            cursor.execute(
                                "UPDATE " + NODE_TABLE + " SET `status` = %s, `audit_status` = %s, "
                                "`revision` = `revision` + 1, `update_time` = CURRENT_TIMESTAMP(3) WHERE `node_id` = %s",
                                (status, next_audit, cur_node.node_id))
                    elif emb_tuple is not None and emb_tuple[0] is not None:
                        cursor.execute(
                            "UPDATE " + NODE_TABLE + " SET `embedding` = %s, `embedding_model` = %s, "
                            "`embedding_content_hash` = %s WHERE `node_id` = %s",
                            (emb_tuple[0], emb_tuple[1], emb_tuple[2], cur_node.node_id))
                else:
                    next_audit = explicit_audit_status if explicit_audit_status is not None else audit_status
                    emb_blob, emb_model, emb_hash = emb_map.get(spec["node_key"], (None, "", ""))
                    cursor.execute(
                        "UPDATE " + NODE_TABLE + " SET `name` = %s, `alias_name` = %s, `description` = %s, "
                        "`data_json` = %s, `content_hash` = %s, `embedding` = %s, `embedding_model` = %s, "
                        "`embedding_content_hash` = %s, `status` = %s, `audit_status` = %s, "
                        "`revision` = `revision` + 1, `update_time` = CURRENT_TIMESTAMP(3) WHERE `node_id` = %s",
                        (spec["name"], compact_json(spec["alias_name"]), spec["description"],
                         compact_json(spec["data_json"]), spec["content_hash"],
                         emb_blob, emb_model, emb_hash, status, next_audit, cur_node.node_id))
            return self._materialize_legacy_row(cursor, ontology_id, expected_legacy_revision=revision)
        return self._tx(replace)

    def update_bundle_status(self, ontology_id: str, revision: int,
                             status: Optional[str] = None, audit_status: Optional[str] = None) -> int:
        def update(cursor):
            cursor.execute("SELECT `ontology_id`, `revision`, `del_flag` FROM " + LEGACY_TABLE +
                           " WHERE `ontology_id` = %s FOR UPDATE", (ontology_id,))
            legacy = cursor.fetchone()
            if legacy is None or int(legacy["del_flag"]) == 1 or int(legacy["revision"]) != revision:
                return 0
            nodes = self._load_bundle_nodes_for_update(cursor, ontology_id, include_deleted=False)
            if not nodes:
                # Transition safety: unbackfilled legacy row.
                cursor.execute(
                    "UPDATE " + LEGACY_TABLE + " SET `status` = COALESCE(%s, `status`), "
                    "`audit_status` = COALESCE(%s, `audit_status`), `revision` = `revision` + 1, "
                    "`update_time` = CURRENT_TIMESTAMP(3) WHERE `ontology_id` = %s AND `revision` = %s AND `del_flag` = 0",
                    (status, audit_status, ontology_id, revision))
                return cursor.rowcount
            cursor.execute(
                "UPDATE " + NODE_TABLE + " SET `status` = COALESCE(%s, `status`), "
                "`audit_status` = COALESCE(%s, `audit_status`), `revision` = `revision` + 1, "
                "`update_time` = CURRENT_TIMESTAMP(3) WHERE `ontology_id` = %s AND `del_flag` = 0",
                (status, audit_status, ontology_id))
            return self._materialize_legacy_row(cursor, ontology_id, expected_legacy_revision=revision)
        return self._tx(update)

    def delete_bundle(self, ontology_id: str, revision: Optional[int], app: Optional[str] = None) -> int:
        def delete(cursor):
            cursor.execute("SELECT `ontology_id`, `app`, `revision`, `del_flag` FROM " + LEGACY_TABLE +
                           " WHERE `ontology_id` = %s FOR UPDATE", (ontology_id,))
            legacy = cursor.fetchone()
            if legacy is None or int(legacy["del_flag"]) == 1:
                return 0
            if app is not None and (legacy["app"] or "") != app:
                return 0
            if revision is not None and int(legacy["revision"]) != revision:
                return 0
            cursor.execute(
                "UPDATE " + NODE_TABLE + " SET `del_flag` = 1, `revision` = `revision` + 1, "
                "`update_time` = CURRENT_TIMESTAMP(3) WHERE `ontology_id` = %s AND `del_flag` = 0",
                (ontology_id,))
            cursor.execute(
                "UPDATE " + LEGACY_TABLE + " SET `del_flag` = 1, `revision` = `revision` + 1, "
                "`update_time` = CURRENT_TIMESTAMP(3) WHERE `ontology_id` = %s AND `del_flag` = 0",
                (ontology_id,))
            return cursor.rowcount
        return self._tx(delete)

    # ------------------------------------------------------------------
    # Fine-grained node CRUD, per-node audit, and retrieval reads
    # ------------------------------------------------------------------
    def select_node_by_id(self, node_id: str) -> Optional[OntologyNodeRow]:
        rows = self._read("SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE + " WHERE `node_id` = %s", (node_id,))
        return to_node_row(rows[0]) if rows else None

    def list_nodes_by_ontology_id(self, ontology_id: str, include_deleted: bool = False) -> List[OntologyNodeRow]:
        sql = "SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE + " WHERE `ontology_id` = %s"
        if not include_deleted:
            sql += " AND `del_flag` = 0"
        sql += " ORDER BY `id` ASC"
        return [to_node_row(r) for r in self._read(sql, (ontology_id,))]

    def list_nodes(self, client: Optional[str] = None, product: Optional[str] = None, app: Optional[str] = "",
                   ontology_id: Optional[str] = None, node_type: Optional[str] = None,
                   status: Optional[str] = None, audit_status: Optional[str] = "approved",
                   usage: Optional[str] = None, scene: Optional[str] = None, q: Optional[str] = None,
                   min_level: Optional[int] = None, max_level: Optional[int] = None,
                   include_deleted: bool = False, limit: int = DEFAULT_PAGE_SIZE,
                   offset: int = 0) -> Tuple[List[OntologyNodeRow], int]:
        where: List[str] = [] if include_deleted else ["`del_flag` = 0"]
        params: List[Any] = []
        for col, val in (("client", client), ("product", product), ("app", app), ("ontology_id", ontology_id),
                         ("node_type", node_type), ("status", status), ("audit_status", audit_status)):
            if val is not None:
                where.append("`%s` = %%s" % col)
                params.append(val)
        if usage:
            where.append("JSON_CONTAINS(`usages`, JSON_QUOTE(%s))")
            params.append(usage)
        if scene:
            where.append("(JSON_LENGTH(`scenes`) = 0 OR JSON_CONTAINS(`scenes`, JSON_QUOTE(%s)))")
            params.append(scene)
        if min_level is not None:
            where.append("`hierarchy_level` >= %s")
            params.append(int(min_level))
        if max_level is not None:
            where.append("`hierarchy_level` <= %s")
            params.append(int(max_level))
        score, score_params = "", []
        order = "`update_time` DESC, `id` DESC"
        if q:
            like = escape_like(q)
            contains, prefix = "%" + like + "%", like + "%"
            where.append("(`name` LIKE %s ESCAPE '!' OR `description` LIKE %s ESCAPE '!' "
                         "OR LOWER(CAST(`alias_name` AS CHAR)) LIKE %s ESCAPE '!')")
            params.extend((contains, contains, "%" + escape_like(q.lower()) + "%"))
            score = (", (CASE WHEN `name` = %s THEN 100 "
                     "WHEN JSON_CONTAINS(`alias_name`, JSON_QUOTE(%s)) THEN 90 "
                     "WHEN `name` LIKE %s ESCAPE '!' THEN 70 "
                     "WHEN `name` LIKE %s ESCAPE '!' THEN 50 ELSE 20 END) AS `q_score`")
            score_params = [q, q, prefix, contains]
            order = "`q_score` DESC, " + order
        where_sql = " AND ".join(where) or "1=1"

        def read(cursor):
            cursor.execute("SELECT COUNT(*) AS total FROM " + NODE_TABLE + " WHERE " + where_sql, tuple(params))
            total = int(cursor.fetchone()["total"])
            cursor.execute("SELECT " + NODE_COLUMNS + score + " FROM " + NODE_TABLE + " WHERE " + where_sql +
                           " ORDER BY " + order + " LIMIT %s OFFSET %s",
                           tuple(score_params + params + [limit, offset]))
            return [to_node_row(r) for r in cursor.fetchall()], total
        return self._read_call(read)

    def select_scope_nodes(self, client: str = "", product: str = "", app: str = "",
                           name: Optional[str] = None, usage: Optional[str] = None,
                           usages: Optional[Sequence[str]] = None, scene: Optional[str] = None,
                           node_types: Optional[Sequence[str]] = None,
                           min_level: Optional[int] = None, max_level: Optional[int] = None,
                           if_none_match_version: Optional[str] = None) -> Dict[str, Any]:
        """Apply 6-layer scope fallback on dops_ontology_node with version short-circuit and usage/level filtering."""
        def read(cursor):
            sql = (
                "SELECT `ontology_id`, `client`, `product`, `app`, MAX(`update_time`) AS `max_update`, "
                "MAX(`id`) AS `max_id`, COUNT(*) AS `approved_count`, "
                "((`client` = %s AND %s != '' AND `app` = %s AND %s != '') * 4 "
                "+ (`client` = %s AND %s != '') * 2 + (`product` = %s AND %s != '')) AS `scope_rank` "
                "FROM " + NODE_TABLE + " WHERE `del_flag` = 0 AND `status` = 'active' AND `audit_status` = 'approved' "
                "AND `node_type` <> 'manifest' AND (`client` = %s OR `client` = '')"
            )
            params: List[Any] = [client, client, app, app, client, client, product, product, client]
            if app:
                sql += " AND ((`app` = %s AND `client` = %s) OR `app` = '')"
                params.extend((app, client))
            else:
                sql += " AND `app` = ''"
            if client and not product:
                sql += " AND (`product` = %s OR `client` = %s)"
                params.extend((product, client))
            else:
                sql += " AND (`product` = %s OR `product` = '')"
                params.append(product)
            if name:
                sql += (" AND `ontology_id` IN (SELECT `ontology_id` FROM " + NODE_TABLE +
                        " WHERE `node_type` = 'manifest' AND `name` = %s AND `del_flag` = 0)")
                params.append(name)
            sql += " GROUP BY `ontology_id`, `client`, `product`, `app` ORDER BY `scope_rank` DESC, (`product` = '') DESC, `max_update` DESC, `max_id` DESC LIMIT 1"
            cursor.execute(sql, tuple(params))
            chosen = cursor.fetchone()
            if not chosen:
                return {"rep": None, "filtered": [], "all_approved": [], "bundle_version": None, "not_modified": False}
            oid = chosen["ontology_id"]
            max_upd = fmt_dt(chosen["max_update"]) if chosen.get("max_update") is not None else ""
            bundle_version = "%s:%s:%s" % (oid, max_upd, int(chosen["approved_count"]))
            rep_stub = OntologyNodeRow(
                node_id="", ontology_id=oid, client=chosen["client"] or "", product=chosen["product"] or "",
                app=chosen["app"] or "", node_type="manifest", node_key=MANIFEST_NODE_KEY, name="",
                alias_name=[], description="", data_json={}, usages=[], scenes=[], content_hash="",
                status="active", audit_status="approved", revision=1, create_time=max_upd, update_time=max_upd,
            )
            if if_none_match_version and if_none_match_version == bundle_version:
                return {"rep": rep_stub, "filtered": [], "all_approved": [],
                        "bundle_version": bundle_version, "not_modified": True}
            cursor.execute(
                "SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE +
                " WHERE `ontology_id` = %s AND `del_flag` = 0 AND `status` = 'active' AND `audit_status` = 'approved' "
                "AND `node_type` <> 'manifest' ORDER BY `id` ASC",
                (oid,))
            all_approved = [to_node_row(r) for r in cursor.fetchall()]
            if not all_approved:
                return {"rep": None, "filtered": [], "all_approved": [], "bundle_version": None, "not_modified": False}
            allowed_types = set(node_types) if node_types else set(BUSINESS_NODE_TYPES)
            usage_filter = set(usages) if usages is not None else ({usage} if usage else None)
            filtered = []
            for node in all_approved:
                if node.node_type not in allowed_types:
                    continue
                if usage_filter is not None and not (usage_filter & set(node.usages)):
                    continue
                if scene and node.scenes and nfkc_casefold(scene) not in {nfkc_casefold(s) for s in node.scenes}:
                    continue
                if min_level is not None and node.hierarchy_level < int(min_level):
                    continue
                if max_level is not None and node.hierarchy_level > int(max_level):
                    continue
                filtered.append(node)
            return {"rep": all_approved[0], "filtered": filtered, "all_approved": all_approved,
                    "bundle_version": bundle_version, "not_modified": False}
        return self._read_call(read)

    def upsert_node(self, validated: ValidatedNode, client: str = "", product: str = "", app: str = "",
                    ontology_id: Optional[str] = None, node_id: Optional[str] = None,
                    revision: Optional[int] = None, status: Optional[str] = None,
                    audit_status: Optional[str] = None, ontology_name: Optional[str] = None) -> Tuple[str, str]:
        pre_emb: Optional[Tuple[Optional[bytes], str, str]] = None
        if self._embedder is not None and validated.node_type != "manifest":
            need_compute = True
            if node_id is not None:
                pre_existing = self.select_node_by_id(node_id)
                if pre_existing is not None and not pre_existing.del_flag:
                    need_compute = self._needs_embedding(
                        pre_existing.embedding, pre_existing.embedding_model,
                        pre_existing.embedding_content_hash, validated.content_hash, validated.node_type,
                    )
            if need_compute:
                emb_map = self._compute_embeddings_for_specs([{
                    "node_key": validated.node_key,
                    "node_type": validated.node_type,
                    "name": validated.name,
                    "alias_name": validated.alias_name,
                    "description": validated.description,
                    "data_json": validated.data_json,
                    "content_hash": validated.content_hash,
                }])
                pre_emb = emb_map.get(validated.node_key, (None, "", ""))

        def upsert(cursor):
            if node_id is not None:
                cursor.execute("SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE +
                               " WHERE `node_id` = %s FOR UPDATE", (node_id,))
                raw = cursor.fetchone()
                if raw is None or int(raw["del_flag"]) == 1:
                    raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体节点不存在或已删除")
                existing = to_node_row(raw)
                if (client, product, app) != (existing.client, existing.product, existing.app):
                    raise OntologyError(ONTOLOGY_SCOPE_IMMUTABLE, 409, "节点作用域不可修改")
                if ontology_id is not None and ontology_id != existing.ontology_id:
                    raise OntologyError(ONTOLOGY_SCOPE_IMMUTABLE, 409, "节点所属本体不可修改")
                if validated.node_type != existing.node_type:
                    raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "节点类型不可修改")
                if revision is not None and existing.revision != revision:
                    raise OntologyError(ONTOLOGY_REVISION_CONFLICT, 409, "revision 不一致，请重新读取当前版本",
                                        [{"current_revision": existing.revision}])
                oid = existing.ontology_id
                siblings = self._load_bundle_nodes_for_update(cursor, oid, include_deleted=False)
                if validated.node_type == "manifest" and validated.name != existing.name:
                    self._check_bundle_name(cursor, existing.client, existing.product, existing.app,
                                            validated.name, exclude_oid=oid)
                if validated.node_key != existing.node_key:
                    for s in siblings:
                        if s.node_id != existing.node_id and s.node_key == validated.node_key:
                            raise OntologyError(ONTOLOGY_NAME_CONFLICT, 409, "同本体内已存在同名节点",
                                                [{"existing_node_id": s.node_id, "node_key": s.node_key}])
                self._validate_node_refs_in_bundle(validated, siblings, exclude_node_id=existing.node_id)
                sibling_ids = {s.node_id for s in siblings if s.node_id != existing.node_id}
                missing_parents = [pid for pid in validated.parent_node_ids if pid not in sibling_ids]
                if missing_parents:
                    raise OntologyError(ONTOLOGY_VALIDATION_FAILED, 422, "显式父节点不存在于当前本体",
                                        [{"path": "parent_node_ids", "reason": "unresolved_reference",
                                          "message": "无效父节点：" + ",".join(missing_parents)}])
                next_status = status if status is not None else existing.status
                content_changed = validated.content_hash != existing.content_hash
                if audit_status is not None:
                    next_audit = audit_status
                elif content_changed:
                    next_audit = DEFAULT_AUDIT_STATUS
                else:
                    next_audit = existing.audit_status
                if content_changed:
                    next_emb, next_emb_model, next_emb_hash = pre_emb if pre_emb is not None else (None, "", "")
                elif pre_emb is not None and pre_emb[0] is not None:
                    next_emb, next_emb_model, next_emb_hash = pre_emb
                else:
                    next_emb, next_emb_model, next_emb_hash = (
                        existing.embedding, existing.embedding_model, existing.embedding_content_hash,
                    )
                cursor.execute(
                    "UPDATE " + NODE_TABLE + " SET `node_key` = %s, `name` = %s, `alias_name` = %s, "
                    "`description` = %s, `data_json` = %s, `usages` = %s, `scenes` = %s, `parent_node_ids` = %s, "
                    "`content_hash` = %s, `embedding` = %s, `embedding_model` = %s, `embedding_content_hash` = %s, "
                    "`status` = %s, `audit_status` = %s, `revision` = `revision` + 1, "
                    "`update_time` = CURRENT_TIMESTAMP(3) WHERE `node_id` = %s AND `del_flag` = 0",
                    (validated.node_key, validated.name, compact_json(validated.alias_name),
                     validated.description, compact_json(validated.data_json), compact_json(validated.usages),
                     compact_json(validated.scenes), compact_json(validated.parent_node_ids),
                     validated.content_hash, next_emb, next_emb_model, next_emb_hash,
                     next_status, next_audit, node_id))
                self._materialize_legacy_row(cursor, oid)
                return node_id, oid

            # Creating a new node.
            target_status = status if status is not None else DEFAULT_STATUS
            target_audit = audit_status if audit_status is not None else DEFAULT_AUDIT_STATUS
            if ontology_id is None:
                if validated.node_type == "manifest":
                    m_name = validated.name
                else:
                    m_name = (ontology_name or "").strip() or (client or product or validated.name)
                self._check_bundle_name(cursor, client, product, app, m_name)
                oid = uuid4().hex
                siblings: List[OntologyNodeRow] = []
                if validated.node_type != "manifest":
                    manifest_node = validate_single_node("manifest", {
                        "schema_version": SCHEMA_VERSION, "name": m_name,
                        "client": client, "product": product,
                    })
                    self._insert_node_row(cursor, {
                        "ontology_id": oid, "client": client, "product": product, "app": app,
                        "node_type": "manifest", "node_key": MANIFEST_NODE_KEY, "name": manifest_node.name,
                        "alias_name": manifest_node.alias_name, "description": manifest_node.description,
                        "data_json": manifest_node.data_json, "usages": manifest_node.usages,
                        "scenes": manifest_node.scenes, "content_hash": manifest_node.content_hash,
                        "status": target_status, "audit_status": target_audit,
                    })
            else:
                oid = ontology_id
                siblings = self._load_bundle_nodes_for_update(cursor, oid, include_deleted=False)
                if not siblings:
                    raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "所属本体不存在或已删除")
                ref_row = siblings[0]
                if (client, product, app) != (ref_row.client, ref_row.product, ref_row.app):
                    raise OntologyError(ONTOLOGY_SCOPE_IMMUTABLE, 409, "节点作用域与所属本体不一致")
                for s in siblings:
                    if s.node_key == validated.node_key:
                        raise OntologyError(ONTOLOGY_NAME_CONFLICT, 409, "同本体内已存在同名节点",
                                            [{"existing_node_id": s.node_id, "node_key": s.node_key}])
            self._validate_node_refs_in_bundle(validated, siblings)
            sibling_ids = {s.node_id for s in siblings}
            missing_parents = [pid for pid in validated.parent_node_ids if pid not in sibling_ids]
            if missing_parents:
                raise OntologyError(ONTOLOGY_VALIDATION_FAILED, 422, "显式父节点不存在于当前本体",
                                    [{"path": "parent_node_ids", "reason": "unresolved_reference",
                                      "message": "无效父节点：" + ",".join(missing_parents)}])
            emb_blob, emb_model, emb_hash = pre_emb if pre_emb is not None else (None, "", "")
            created_id = self._insert_node_row(cursor, {
                "ontology_id": oid, "client": client, "product": product, "app": app,
                "node_type": validated.node_type, "node_key": validated.node_key, "name": validated.name,
                "alias_name": validated.alias_name, "description": validated.description,
                "data_json": validated.data_json, "usages": validated.usages,
                "scenes": validated.scenes, "parent_node_ids": validated.parent_node_ids,
                "content_hash": validated.content_hash,
                "embedding": emb_blob, "embedding_model": emb_model, "embedding_content_hash": emb_hash,
                "status": target_status, "audit_status": target_audit,
            })
            self._materialize_legacy_row(cursor, oid)
            return created_id, oid
        return self._tx(upsert)

    def audit_nodes(self, items: Sequence[Dict[str, Any]]) -> List[OntologyNodeRow]:
        def audit(cursor):
            touched_oids: List[str] = []
            updated_ids: List[str] = []
            for item in items:
                nid = item["node_id"]
                cursor.execute("SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE +
                               " WHERE `node_id` = %s FOR UPDATE", (nid,))
                raw = cursor.fetchone()
                if raw is None or int(raw["del_flag"]) == 1:
                    raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体节点不存在或已删除", [{"node_id": nid}])
                row = to_node_row(raw)
                if item.get("app") is not None and row.app != item["app"]:
                    raise OntologyError(ONTOLOGY_SCOPE_IMMUTABLE, 409, "节点 app 不匹配", [{"node_id": nid}])
                if row.revision != item["revision"]:
                    raise OntologyError(ONTOLOGY_REVISION_CONFLICT, 409, "revision 不一致，请重新读取当前版本",
                                        [{"node_id": nid, "current_revision": row.revision}])
                next_status = item["status"] if item.get("status") is not None else row.status
                next_audit = item["audit_status"] if item.get("audit_status") is not None else row.audit_status
                next_usages = item["usages"] if item.get("usages") is not None else row.usages
                next_scenes = item["scenes"] if item.get("scenes") is not None else row.scenes
                next_parents = item["parent_node_ids"] if item.get("parent_node_ids") is not None else row.parent_node_ids
                if item.get("parent_node_ids") is not None:
                    siblings = self._load_bundle_nodes_for_update(cursor, row.ontology_id, include_deleted=False)
                    sibling_ids = {s.node_id for s in siblings if s.node_id != row.node_id}
                    missing = [pid for pid in next_parents if pid not in sibling_ids]
                    if missing:
                        raise OntologyError(ONTOLOGY_VALIDATION_FAILED, 422, "显式父节点不存在于当前本体",
                                            [{"node_id": nid, "missing_parents": missing}])
                cursor.execute(
                    "UPDATE " + NODE_TABLE + " SET `status` = %s, `audit_status` = %s, `usages` = %s, "
                    "`scenes` = %s, `parent_node_ids` = %s, `revision` = `revision` + 1, "
                    "`update_time` = CURRENT_TIMESTAMP(3) "
                    "WHERE `node_id` = %s AND `revision` = %s AND `del_flag` = 0",
                    (next_status, next_audit, compact_json(next_usages), compact_json(next_scenes),
                     compact_json(next_parents), nid, item["revision"]))
                updated_ids.append(nid)
                if row.ontology_id not in touched_oids:
                    touched_oids.append(row.ontology_id)
            for oid in touched_oids:
                self._materialize_legacy_row(cursor, oid)
            out: List[OntologyNodeRow] = []
            for nid in updated_ids:
                cursor.execute("SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE + " WHERE `node_id` = %s", (nid,))
                out.append(to_node_row(cursor.fetchone()))
            return out
        return self._tx(audit)

    def delete_node(self, node_id: str, revision: Optional[int] = None, app: Optional[str] = None,
                    force: bool = False) -> Tuple[int, OntologyNodeRow]:
        def delete(cursor):
            cursor.execute("SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE +
                           " WHERE `node_id` = %s FOR UPDATE", (node_id,))
            raw = cursor.fetchone()
            if raw is None:
                raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体节点不存在或已删除")
            row = to_node_row(raw)
            if app is not None and row.app != app:
                raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "本体节点不存在或已删除")
            if row.del_flag:
                return 0, row
            if revision is not None and row.revision != revision:
                raise OntologyError(ONTOLOGY_REVISION_CONFLICT, 409, "revision 不一致，请重新读取当前版本",
                                    [{"current_revision": row.revision}])
            if not force and row.node_type in ("object_type", "value_set"):
                siblings = self._load_bundle_nodes_for_update(cursor, row.ontology_id, include_deleted=False)
                dependents = []
                for s in siblings:
                    if s.node_id == row.node_id:
                        continue
                    if row.node_key in referenced_node_keys(s.node_type, s.data_json):
                        dependents.append({"node_id": s.node_id, "node_key": s.node_key, "name": s.name})
                if dependents:
                    raise OntologyError(ONTOLOGY_NODE_DEPENDENCY, 409,
                                        "存在其他活跃节点依赖该节点，请先删除依赖节点或显式 force=true",
                                        dependents[:20])
            cursor.execute(
                "UPDATE " + NODE_TABLE + " SET `del_flag` = 1, `revision` = `revision` + 1, "
                "`update_time` = CURRENT_TIMESTAMP(3) WHERE `node_id` = %s AND `del_flag` = 0",
                (node_id,))
            count = cursor.rowcount
            self._materialize_legacy_row(cursor, row.ontology_id)
            cursor.execute("SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE + " WHERE `node_id` = %s", (node_id,))
            return count, to_node_row(cursor.fetchone())
        return self._tx(delete)

    def backfill_from_legacy(self, dry_run: bool = False, include_deleted: bool = False) -> Dict[str, Any]:
        """Idempotently backfill existing dops_ontology rows into dops_ontology_node without modifying dops_ontology."""
        def work(cursor):
            sql = ("SELECT `ontology_id`, `client`, `product`, `app`, `name`, `status`, `audit_status`, "
                   "`del_flag`, `data_json` FROM " + LEGACY_TABLE)
            if not include_deleted:
                sql += " WHERE `del_flag` = 0"
            sql += " ORDER BY `id` ASC"
            cursor.execute(sql)
            legacy_rows = list(cursor.fetchall())
            summary = {"total_legacy": len(legacy_rows), "migrated_bundles": 0, "skipped_existing": 0,
                       "inserted_nodes": 0, "roundtrip_verified": 0, "details": []}
            for r in legacy_rows:
                oid = r["ontology_id"]
                cursor.execute("SELECT COUNT(*) AS cnt FROM " + NODE_TABLE + " WHERE `ontology_id` = %s", (oid,))
                existing_cnt = int(cursor.fetchone()["cnt"])
                if existing_cnt > 0:
                    summary["skipped_existing"] += 1
                    summary["details"].append({"ontology_id": oid, "name": r["name"], "action": "skipped", "existing_nodes": existing_cnt})
                    continue
                doc = _load_json(r["data_json"], {})
                specs = decompose_document(doc, oid, app=r["app"] or "",
                                           status=r["status"], audit_status=r["audit_status"])
                # Verify lossless round-trip in memory before writing.
                sim_rows = [OntologyNodeRow(
                    node_id=str(i), ontology_id=s["ontology_id"], client=s["client"], product=s["product"],
                    app=s["app"], node_type=s["node_type"], node_key=s["node_key"], name=s["name"],
                    alias_name=s["alias_name"], description=s["description"], data_json=s["data_json"],
                    usages=s["usages"], scenes=s["scenes"], content_hash=s["content_hash"],
                    status=s["status"], audit_status=s["audit_status"], revision=1,
                    create_time="", update_time="", del_flag=int(r["del_flag"]), id=i,
                ) for i, s in enumerate(specs, 1)]
                if not int(r["del_flag"]):
                    agg = aggregate_legacy_document(sim_rows)
                    canonical_source = validate_document(doc).document
                    if agg is None or agg.data_json != canonical_source:
                        raise OntologyError(ONTOLOGY_INTERNAL_ERROR, 500, "回填无损往返校验失败", [{"ontology_id": oid}])
                    summary["roundtrip_verified"] += 1
                if not dry_run:
                    for s in specs:
                        s["del_flag"] = int(r["del_flag"])
                        self._insert_node_row(cursor, s)
                    if not int(r["del_flag"]):
                        inserted = self._load_bundle_nodes_for_update(cursor, oid, include_deleted=False)
                        self._recompute_bundle_levels(cursor, inserted)
                summary["migrated_bundles"] += 1
                summary["inserted_nodes"] += len(specs)
                summary["details"].append({"ontology_id": oid, "name": r["name"],
                                           "action": "dry_run" if dry_run else "migrated", "nodes": len(specs)})
            return summary
        return self._read_call(work) if dry_run else self._tx(work)

    def recompute_all_hierarchy_levels(self) -> Dict[str, Any]:
        """Recompute and persist shortest-path hierarchy_level for all active bundles in dops_ontology_node."""
        def work(cursor):
            cursor.execute("SELECT DISTINCT `ontology_id` FROM " + NODE_TABLE + " WHERE `del_flag` = 0 ORDER BY `ontology_id`")
            oids = [r["ontology_id"] for r in cursor.fetchall()]
            updated_total = 0
            per_bundle = []
            for oid in oids:
                nodes = self._load_bundle_nodes_for_update(cursor, oid, include_deleted=False)
                changed = self._recompute_bundle_levels(cursor, nodes)
                updated_total += changed
                levels = compute_hierarchy_levels(nodes)
                dist: Dict[int, int] = {}
                for n in nodes:
                    if n.node_type != "manifest":
                        lvl = levels.get(n.node_id, 0)
                        dist[lvl] = dist.get(lvl, 0) + 1
                per_bundle.append({"ontology_id": oid, "nodes": len(nodes), "updated": changed, "level_dist": dist})
            return {"bundles": len(oids), "updated_nodes": updated_total, "details": per_bundle}
        return self._tx(work)

    def backfill_embeddings(self, batch_size: int = EMBEDDING_BATCH_SIZE,
                            dry_run: bool = False, force: bool = False) -> Dict[str, Any]:
        """Offline backfill of persisted L2-normalized float32 embeddings in <=10 batches."""
        if self._embedder is None:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "未配置 embedding 模型，无法回填节点向量")
        chunk_size = min(max(1, int(batch_size)), EMBEDDING_BATCH_SIZE)
        model_id = embedding_model_id(self._embedder)
        rows = [
            to_node_row(r)
            for r in self._read(
                "SELECT " + NODE_COLUMNS + " FROM " + NODE_TABLE +
                " WHERE `del_flag` = 0 AND `node_type` <> 'manifest' ORDER BY `id` ASC",
                (),
            )
        ]
        pending = [
            row for row in rows
            if force or self._needs_embedding(row.embedding, row.embedding_model,
                                              row.embedding_content_hash, row.content_hash, row.node_type)
        ]
        summary: Dict[str, Any] = {
            "model": model_id,
            "batch_size": chunk_size,
            "total_active_nodes": len(rows),
            "pending_nodes": len(pending),
            "skipped_up_to_date": len(rows) - len(pending),
            "updated_nodes": 0,
            "failed_nodes": 0,
            "failed_node_ids": [],
            "dry_run": bool(dry_run),
        }
        if dry_run or not pending:
            return summary
        for start in range(0, len(pending), chunk_size):
            chunk = pending[start:start + chunk_size]
            texts = [
                build_node_embedding_text(n.node_type, n.name, n.alias_name, n.description, n.data_json)
                for n in chunk
            ]
            try:
                raw_vecs = self._embedder.text2embedding(texts[0] if len(texts) == 1 else texts)
                vec_list = [raw_vecs] if len(texts) == 1 else list(raw_vecs)
            except Exception:
                logger.warning("backfill_embeddings batch failed: size=%s", len(chunk), exc_info=True)
                summary["failed_nodes"] += len(chunk)
                summary["failed_node_ids"].extend(n.node_id for n in chunk)
                continue
            updates: List[Tuple[bytes, str, str, str]] = []
            for node, vec in zip(chunk, vec_list):
                packed = normalize_and_pack_embedding(vec)
                if packed is None:
                    summary["failed_nodes"] += 1
                    summary["failed_node_ids"].append(node.node_id)
                else:
                    updates.append((packed, model_id, node.content_hash, node.node_id))
            if not updates:
                continue

            def write_batch(cursor, batch=updates):
                for packed, mid, chash, nid in batch:
                    cursor.execute(
                        "UPDATE " + NODE_TABLE + " SET `embedding` = %s, `embedding_model` = %s, "
                        "`embedding_content_hash` = %s WHERE `node_id` = %s AND `del_flag` = 0",
                        (packed, mid, chash, nid),
                    )
                return len(batch)

            summary["updated_nodes"] += self._tx(write_batch)
        return summary
