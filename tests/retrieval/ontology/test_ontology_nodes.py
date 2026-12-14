"""Tests for dops_ontology_node decomposition, write convergence, legacy aggregation, HTTP routes, and backfill CLI."""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from kdb.entrypoints.cli.tools.ontology_backfill_nodes import main as backfill_main
from kdb.entrypoints.http.retrieval.ontology_routes import (get_node_service, get_service,
                                                            register_ontology_routes)
from kdb.retrieval.ontology.errors import (OntologyError, ONTOLOGY_NAME_CONFLICT,
                                           ONTOLOGY_NODE_DEPENDENCY, ONTOLOGY_NOT_FOUND,
                                           ONTOLOGY_REVISION_CONFLICT, ONTOLOGY_SCOPE_IMMUTABLE)
from kdb.retrieval.ontology.node_repository import OntologyNodeRepository
from kdb.retrieval.ontology.node_service import OntologyNodeService
from kdb.retrieval.ontology.nodes import (OntologyNodeRow, aggregate_legacy_document,
                                          compute_hierarchy_levels, decompose_document,
                                          make_node_key, rank_nodes_for_query, referenced_node_keys,
                                          validate_single_node)
from kdb.retrieval.ontology.repository import OntologyRow
from kdb.retrieval.ontology.schema import MANIFEST_NODE_KEY, SCHEMA_VERSION
from kdb.retrieval.ontology.service import OntologyService
from kdb.retrieval.ontology.validation import nfkc_casefold, validate_document

ROOT = Path(__file__).resolve().parents[3]


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


class ConvergedMemoryStore:
    """In-memory twin of dops_ontology_node (SSOT) + dops_ontology (materialized summary)."""

    def __init__(self):
        self.nodes = {}
        self.legacy = {}
        self._seq = 0

    def _next_id(self) -> int:
        self._seq += 1
        return self._seq

    def _materialize(self, oid: str, expected_rev=None) -> int:
        rows = sorted([n for n in self.nodes.values() if n.ontology_id == oid and not n.del_flag], key=lambda x: x.id)
        if rows:
            levels = compute_hierarchy_levels(rows)
            for n in rows:
                if n.node_id in levels:
                    n.hierarchy_level = levels[n.node_id]
        agg = aggregate_legacy_document(rows)
        old = self.legacy.get(oid)
        if agg is None:
            if old is None or old.del_flag:
                return 0
            if expected_rev is not None and old.revision != expected_rev:
                return 0
            old.del_flag = 1
            old.revision += 1
            return 1
        now = _now()
        if old is None:
            self.legacy[oid] = OntologyRow(
                oid, agg.client, agg.product, agg.app, agg.name, list(agg.alias_name), agg.description,
                agg.status, agg.audit_status, 1, now, now, 0, deepcopy(agg.data_json),
            )
            return 1
        if expected_rev is not None and (old.del_flag or old.revision != expected_rev):
            return 0
        old.name = agg.name
        old.alias_name = list(agg.alias_name)
        old.description = agg.description
        old.data_json = deepcopy(agg.data_json)
        old.status = agg.status
        old.audit_status = agg.audit_status
        old.del_flag = 0
        old.revision += 1
        old.update_time = now
        return 1

    # Legacy read methods (for OntologyService.repo)
    def select_ontology_by_id(self, oid):
        return deepcopy(self.legacy.get(oid))

    def select_ontology(self, client, product, name, app=""):
        rows = [r for r in self.legacy.values() if not r.del_flag and r.status == "active" and r.audit_status == "approved"
                and r.client in (client, "")
                and (((r.app == app and r.client == client) or r.app == "") if app else r.app == "")
                and (r.product in (product, "") or (client and not product and r.client == client))
                and (not name or r.name == name)]
        def rank(r):
            return (4 * bool(client and app and r.client == client and r.app == app)
                    + 2 * bool(client and r.client == client)
                    + bool(product and r.product == product), not r.product, r.update_time)
        return deepcopy(max(rows, key=rank)) if rows else None

    def list_ontologies(self, **filters):
        rows = [r for r in self.legacy.values() if (filters["include_deleted"] or not r.del_flag)
                and all(filters.get(k) is None or getattr(r, k) == filters.get(k)
                        for k in ("client", "product", "app", "status", "audit_status"))]
        start = filters["offset"]
        return deepcopy(rows[start:start + filters["limit"]]), len(rows)

    # Converged write methods (OntologyNodeRepository interface)
    def _check_bundle_name(self, client, product, app, name, exclude=None):
        for n in self.nodes.values():
            if (not n.del_flag and n.node_type == "manifest" and n.ontology_id != exclude
                    and (n.client, n.product, n.app, n.name) == (client, product, app, name)):
                raise OntologyError(ONTOLOGY_NAME_CONFLICT, 409, "duplicate", [{"existing_ontology_id": n.ontology_id}])

    def _add_node(self, spec) -> str:
        nid = uuid4().hex
        now = _now()
        self.nodes[nid] = OntologyNodeRow(
            node_id=nid, ontology_id=spec["ontology_id"], client=spec["client"], product=spec["product"],
            app=spec["app"], node_type=spec["node_type"], node_key=spec["node_key"], name=spec["name"],
            alias_name=list(spec["alias_name"]), description=spec["description"],
            data_json=deepcopy(spec["data_json"]), usages=list(spec["usages"]), scenes=list(spec["scenes"]),
            content_hash=spec["content_hash"], status=spec["status"], audit_status=spec["audit_status"],
            revision=1, create_time=now, update_time=now, del_flag=0, id=self._next_id(),
            parent_node_ids=list(spec.get("parent_node_ids", [])),
            hierarchy_level=int(spec.get("hierarchy_level", 0)),
        )
        return nid

    def insert_bundle_document(self, vd, status, audit_status="pending", app=""):
        self._check_bundle_name(vd.client, vd.product, app, vd.name)
        oid = uuid4().hex
        for spec in decompose_document(vd.document, oid, app=app, status=status, audit_status=audit_status):
            self._add_node(spec)
        self._materialize(oid)
        return oid

    def replace_bundle_document(self, oid, revision, vd, status, audit_status="pending", app="", explicit_audit_status=None):
        old = self.legacy.get(oid)
        if old is None or old.del_flag or old.revision != revision:
            return 0
        self._check_bundle_name(vd.client, vd.product, app, vd.name, exclude=oid)
        existing = [n for n in self.nodes.values() if n.ontology_id == oid and not n.del_flag]
        by_key = {n.node_key: n for n in existing}
        desired = decompose_document(vd.document, oid, app=app, status=status, audit_status=audit_status)
        desired_keys = {s["node_key"] for s in desired}
        for n in existing:
            if n.node_key not in desired_keys:
                n.del_flag = 1
                n.revision += 1
        for spec in desired:
            cur = by_key.get(spec["node_key"])
            if cur is None:
                self._add_node(spec)
            elif spec["node_type"] == "manifest":
                cur.name, cur.alias_name, cur.description = spec["name"], list(spec["alias_name"]), spec["description"]
                cur.data_json, cur.content_hash = deepcopy(spec["data_json"]), spec["content_hash"]
                cur.status = status
                cur.audit_status = explicit_audit_status if explicit_audit_status is not None else audit_status
                cur.revision += 1
            elif cur.content_hash == spec["content_hash"]:
                next_audit = explicit_audit_status if explicit_audit_status is not None else cur.audit_status
                if cur.status != status or cur.audit_status != next_audit:
                    cur.status, cur.audit_status = status, next_audit
                    cur.revision += 1
            else:
                cur.name, cur.alias_name, cur.description = spec["name"], list(spec["alias_name"]), spec["description"]
                cur.data_json, cur.content_hash = deepcopy(spec["data_json"]), spec["content_hash"]
                cur.status = status
                cur.audit_status = explicit_audit_status if explicit_audit_status is not None else audit_status
                cur.revision += 1
        return self._materialize(oid, expected_rev=revision)

    def update_bundle_status(self, oid, revision, status=None, audit_status=None):
        old = self.legacy.get(oid)
        if old is None or old.del_flag or old.revision != revision:
            return 0
        for n in self.nodes.values():
            if n.ontology_id == oid and not n.del_flag:
                if status is not None:
                    n.status = status
                if audit_status is not None:
                    n.audit_status = audit_status
                n.revision += 1
        return self._materialize(oid, expected_rev=revision)

    def delete_bundle(self, oid, revision=None, app=None):
        old = self.legacy.get(oid)
        if old is None or old.del_flag or (app is not None and old.app != app) or (revision is not None and old.revision != revision):
            return 0
        for n in self.nodes.values():
            if n.ontology_id == oid and not n.del_flag:
                n.del_flag = 1
                n.revision += 1
        old.del_flag = 1
        old.revision += 1
        return 1

    # Node-level read/write/audit/search
    def select_node_by_id(self, node_id):
        return deepcopy(self.nodes.get(node_id))

    def list_nodes(self, **f):
        rows = []
        for n in self.nodes.values():
            if not f["include_deleted"] and n.del_flag:
                continue
            if any(f.get(k) is not None and getattr(n, k) != f.get(k)
                   for k in ("client", "product", "app", "ontology_id", "node_type", "status", "audit_status")):
                continue
            if f.get("usage") and f["usage"] not in n.usages:
                continue
            if f.get("scene") and n.scenes and nfkc_casefold(f["scene"]) not in {nfkc_casefold(s) for s in n.scenes}:
                continue
            if f.get("min_level") is not None and n.hierarchy_level < int(f["min_level"]):
                continue
            if f.get("max_level") is not None and n.hierarchy_level > int(f["max_level"]):
                continue
            if f.get("q"):
                q = f["q"].lower()
                hay = (n.name + " " + n.description + " " + " ".join(n.alias_name)).lower()
                if q not in hay:
                    continue
            rows.append(n)
        rows.sort(key=lambda r: (r.update_time, r.id), reverse=True)
        start = f["offset"]
        return deepcopy(rows[start:start + f["limit"]]), len(rows)

    def select_scope_nodes(self, client="", product="", app="", name=None, usage=None, usages=None,
                           scene=None, node_types=None, min_level=None, max_level=None,
                           if_none_match_version=None):
        groups = {}
        for n in self.nodes.values():
            if n.del_flag or n.status != "active" or n.audit_status != "approved" or n.node_type == "manifest":
                continue
            if n.client not in (client, ""):
                continue
            if app:
                if not ((n.app == app and n.client == client) or n.app == ""):
                    continue
            elif n.app != "":
                continue
            if not (n.product in (product, "") or (client and not product and n.client == client)):
                continue
            groups.setdefault(n.ontology_id, []).append(n)
        if name:
            valid_oids = {n.ontology_id for n in self.nodes.values()
                          if not n.del_flag and n.node_type == "manifest" and n.name == name}
            groups = {k: v for k, v in groups.items() if k in valid_oids}
        if not groups:
            return {"rep": None, "filtered": [], "all_approved": [], "bundle_version": None, "not_modified": False}
        def rank(item):
            _, ns = item
            r = ns[0]
            return (4 * bool(client and app and r.client == client and r.app == app)
                    + 2 * bool(client and r.client == client)
                    + bool(product and r.product == product), not r.product, max(x.update_time for x in ns))
        oid, all_approved = max(groups.items(), key=rank)
        all_approved = sorted(all_approved, key=lambda x: x.id)
        max_upd = max(x.update_time for x in all_approved)
        bundle_version = "%s:%s:%s" % (oid, max_upd, len(all_approved))
        if if_none_match_version and if_none_match_version == bundle_version:
            return {"rep": deepcopy(all_approved[0]), "filtered": [], "all_approved": [],
                    "bundle_version": bundle_version, "not_modified": True}
        allowed = set(node_types) if node_types else {"object_type", "relation", "value_set", "rule", "term"}
        usage_filter = set(usages) if usages is not None else ({usage} if usage else None)
        filtered = [n for n in all_approved if n.node_type in allowed
                    and (usage_filter is None or bool(usage_filter & set(n.usages)))
                    and (not scene or not n.scenes or nfkc_casefold(scene) in {nfkc_casefold(s) for s in n.scenes})
                    and (min_level is None or n.hierarchy_level >= int(min_level))
                    and (max_level is None or n.hierarchy_level <= int(max_level))]
        return {"rep": deepcopy(all_approved[0]), "filtered": deepcopy(filtered),
                "all_approved": deepcopy(all_approved), "bundle_version": bundle_version, "not_modified": False}

    def upsert_node(self, validated, client="", product="", app="", ontology_id=None, node_id=None,
                    revision=None, status=None, audit_status=None, ontology_name=None):
        if node_id is not None:
            existing = self.nodes.get(node_id)
            if existing is None or existing.del_flag:
                raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "missing")
            if (client, product, app) != (existing.client, existing.product, existing.app):
                raise OntologyError(ONTOLOGY_SCOPE_IMMUTABLE, 409, "scope immutable")
            if revision is not None and existing.revision != revision:
                raise OntologyError(ONTOLOGY_REVISION_CONFLICT, 409, "stale", [{"current_revision": existing.revision}])
            changed = validated.content_hash != existing.content_hash
            existing.node_key, existing.name = validated.node_key, validated.name
            existing.alias_name, existing.description = list(validated.alias_name), validated.description
            existing.data_json, existing.content_hash = deepcopy(validated.data_json), validated.content_hash
            existing.usages, existing.scenes = list(validated.usages), list(validated.scenes)
            existing.parent_node_ids = list(validated.parent_node_ids)
            if status is not None:
                existing.status = status
            if audit_status is not None:
                existing.audit_status = audit_status
            elif changed:
                existing.audit_status = "pending"
            existing.revision += 1
            self._materialize(existing.ontology_id)
            return node_id, existing.ontology_id
        t_status = status or "active"
        t_audit = audit_status or "pending"
        if ontology_id is None:
            oid = uuid4().hex
            if validated.node_type != "manifest":
                m_name = (ontology_name or "").strip() or (client or product or validated.name)
                m = validate_single_node("manifest", {"schema_version": SCHEMA_VERSION, "name": m_name,
                                                      "client": client, "product": product})
                self._add_node({"ontology_id": oid, "client": client, "product": product, "app": app,
                                "node_type": "manifest", "node_key": MANIFEST_NODE_KEY, "name": m.name,
                                "alias_name": m.alias_name, "description": m.description, "data_json": m.data_json,
                                "usages": m.usages, "scenes": m.scenes, "content_hash": m.content_hash,
                                "status": t_status, "audit_status": t_audit})
        else:
            oid = ontology_id
            siblings = [n for n in self.nodes.values() if n.ontology_id == oid and not n.del_flag]
            if not siblings:
                raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "bundle missing")
            if any(s.node_key == validated.node_key for s in siblings):
                raise OntologyError(ONTOLOGY_NAME_CONFLICT, 409, "duplicate node_key")
        nid = self._add_node({"ontology_id": oid, "client": client, "product": product, "app": app,
                              "node_type": validated.node_type, "node_key": validated.node_key, "name": validated.name,
                              "alias_name": validated.alias_name, "description": validated.description,
                              "data_json": validated.data_json, "usages": validated.usages, "scenes": validated.scenes,
                              "parent_node_ids": validated.parent_node_ids,
                              "content_hash": validated.content_hash, "status": t_status, "audit_status": t_audit})
        self._materialize(oid)
        return nid, oid

    def audit_nodes(self, items):
        touched, out_ids = [], []
        for item in items:
            row = self.nodes.get(item["node_id"])
            if row is None or row.del_flag:
                raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "missing")
            if row.revision != item["revision"]:
                raise OntologyError(ONTOLOGY_REVISION_CONFLICT, 409, "stale", [{"current_revision": row.revision}])
            if item.get("status") is not None:
                row.status = item["status"]
            if item.get("audit_status") is not None:
                row.audit_status = item["audit_status"]
            if item.get("usages") is not None:
                row.usages = list(item["usages"])
            if item.get("scenes") is not None:
                row.scenes = list(item["scenes"])
            if item.get("parent_node_ids") is not None:
                row.parent_node_ids = list(item["parent_node_ids"])
            row.revision += 1
            out_ids.append(row.node_id)
            if row.ontology_id not in touched:
                touched.append(row.ontology_id)
        for oid in touched:
            self._materialize(oid)
        return [deepcopy(self.nodes[nid]) for nid in out_ids]

    def delete_node(self, node_id, revision=None, app=None, force=False):
        row = self.nodes.get(node_id)
        if row is None or (app is not None and row.app != app):
            raise OntologyError(ONTOLOGY_NOT_FOUND, 404, "missing")
        if row.del_flag:
            return 0, deepcopy(row)
        if revision is not None and row.revision != revision:
            raise OntologyError(ONTOLOGY_REVISION_CONFLICT, 409, "stale")
        if not force and row.node_type in ("object_type", "value_set"):
            deps = [s for s in self.nodes.values()
                    if s.ontology_id == row.ontology_id and not s.del_flag and s.node_id != row.node_id
                    and row.node_key in referenced_node_keys(s.node_type, s.data_json)]
            if deps:
                raise OntologyError(ONTOLOGY_NODE_DEPENDENCY, 409, "has dependents", [{"node_id": deps[0].node_id}])
        row.del_flag = 1
        row.revision += 1
        self._materialize(row.ontology_id)
        return 1, deepcopy(row)


# ------------------------------------------------------------------
# 1. Pure decomposition, validation & lossless round-trip tests
# ------------------------------------------------------------------
@pytest.mark.parametrize("seed_file", [
    "resources/ontology/global_base.v1.json",
    "resources/ontology/ecommerce_industry.v1.json",
    "resources/ontology/customer_wayfair.v1.json",
])
def test_seed_documents_decompose_and_aggregate_losslessly(seed_file):
    raw = json.loads((ROOT / seed_file).read_text(encoding="utf-8"))
    vd = validate_document(raw)
    oid = uuid4().hex
    specs = decompose_document(vd.document, oid, status="active", audit_status="approved")
    rows = [OntologyNodeRow(
        node_id=str(i), ontology_id=s["ontology_id"], client=s["client"], product=s["product"],
        app=s["app"], node_type=s["node_type"], node_key=s["node_key"], name=s["name"],
        alias_name=s["alias_name"], description=s["description"], data_json=s["data_json"],
        usages=s["usages"], scenes=s["scenes"], content_hash=s["content_hash"],
        status=s["status"], audit_status=s["audit_status"], revision=1,
        create_time="", update_time="", del_flag=0, id=i,
    ) for i, s in enumerate(specs, 1)]
    agg = aggregate_legacy_document(rows)
    assert agg is not None
    assert agg.data_json == vd.document
    assert (agg.status, agg.audit_status) == ("active", "approved")
    assert agg.pruned_node_keys == ()


def test_partial_audit_aggregation_prunes_unapproved_and_dangling_refs():
    seed = json.loads((ROOT / "resources/ontology/customer_wayfair.v1.json").read_text(encoding="utf-8"))
    vd = validate_document(seed)
    oid = uuid4().hex
    specs = decompose_document(vd.document, oid, status="active", audit_status="approved")
    rows = [OntologyNodeRow(
        node_id=str(i), ontology_id=s["ontology_id"], client=s["client"], product=s["product"],
        app=s["app"], node_type=s["node_type"], node_key=s["node_key"], name=s["name"],
        alias_name=s["alias_name"], description=s["description"], data_json=s["data_json"],
        usages=s["usages"], scenes=s["scenes"], content_hash=s["content_hash"],
        status="active", audit_status="approved", revision=1,
        create_time="", update_time="", del_flag=0, id=i,
    ) for i, s in enumerate(specs, 1)]
    # Mark "订单" object_type as pending -> its rule "退款时效" and relation "承接订单" must be pruned cleanly.
    for r in rows:
        if r.node_key == make_node_key("object_type", "订单"):
            r.audit_status = "pending"
    agg = aggregate_legacy_document(rows)
    assert agg is not None
    assert (agg.status, agg.audit_status) == ("active", "approved")
    assert [o["name"] for o in agg.data_json["object_types"]] == ["客户", "门店"]
    assert [r["name"] for r in agg.data_json["relations"]] == ["拥有门店"]
    assert agg.data_json["rules"] == []
    assert make_node_key("relation", "承接订单") in agg.pruned_node_keys
    assert make_node_key("rule", "退款时效") in agg.pruned_node_keys


def test_single_node_validation_and_usages_scenes_defaults():
    node = validate_single_node("term", {"name": "Non-WC Hub", "alias_name": ["非西海岸枢纽"], "description": "非西海岸枢纽仓"})
    assert node.node_key == "term:non-wc hub"
    assert node.usages == ["retrieval", "answer_context"]
    assert node.scenes == []
    rule = validate_single_node("rule", {"name": "不报价", "condition": "问报价", "effect": "转人工", "severity": "hard"})
    assert rule.usages == ["answer_policy"]
    with pytest.raises(OntologyError) as bad_usage:
        validate_single_node("term", {"name": "A", "description": "B"}, usages=["invalid"])
    assert bad_usage.value.http_status == 400
    with pytest.raises(OntologyError) as reserved:
        validate_single_node("term", {"name": "A", "description": "B", "audit_status": "approved"})
    assert reserved.value.code == "ONTOLOGY_RESERVED_FIELD"


# ------------------------------------------------------------------
# 2. Write convergence, diff preservation, per-node audit & HTTP API
# ------------------------------------------------------------------
def test_converged_writes_keep_legacy_api_transparent_and_preserve_unchanged_audits():
    store = ConvergedMemoryStore()
    legacy_svc = OntologyService(store, node_repo=store)
    node_svc = OntologyNodeService(store)
    seed = json.loads((ROOT / "resources/ontology/customer_wayfair.v1.json").read_text(encoding="utf-8"))

    # Legacy insert writes dops_ontology_node first and materializes dops_ontology.
    created = legacy_svc.insert_ontology({"data_json": seed, "audit_status": "approved"})["ontology"]
    oid = created["ontology_id"]
    assert legacy_svc.select_ontology("wayfair", "ecommerce")["ontology"]["ontology_id"] == oid
    all_nodes = node_svc.list_nodes(client="wayfair", product="ecommerce", ontology_id=oid, audit_status="all")["items"]
    # 1 manifest + 3 object_types + 2 relations + 2 value_sets + 1 rule + 1 term = 10 nodes
    assert len(all_nodes) == 10
    assert all("data_json" not in node for node in all_nodes)
    with_document = node_svc.list_nodes(client="wayfair", product="ecommerce", ontology_id=oid,
                                        audit_status="all", include_document=True)["items"]
    assert all(isinstance(node["data_json"], dict) for node in with_document)
    assert {node["node_key"] for node in with_document} == {node["node_key"] for node in all_nodes}

    # Replace whole doc adding 1 new term without passing audit_status:
    # unchanged nodes keep approved; only manifest + new term become pending.
    updated_doc = deepcopy(seed)
    updated_doc["terms"].append({"name": "Non-WC Hub", "alias_name": ["非西海岸枢纽"], "description": "非西海岸枢纽仓"})
    rep = legacy_svc.update_ontology(oid, {"revision": 1, "data_json": updated_doc})["ontology"]
    assert rep["audit_status"] == "pending"  # Legacy contract preserved!
    nodes_after = node_svc.list_nodes(client="wayfair", product="ecommerce", ontology_id=oid, audit_status="all")["items"]
    by_key = {n["node_key"]: n for n in nodes_after}
    assert by_key[make_node_key("object_type", "客户")]["audit_status"] == "approved"
    assert by_key[make_node_key("term", "Non-WC Hub")]["audit_status"] == "pending"
    assert by_key[MANIFEST_NODE_KEY]["audit_status"] == "pending"

    # Audit ONLY manifest -> unchanged approved nodes immediately reappear in legacy /select_ontology,
    # while the new pending term is NOT leaked!
    manifest_node = by_key[MANIFEST_NODE_KEY]
    node_svc.audit_nodes({"items": [{"node_id": manifest_node["node_id"], "revision": manifest_node["revision"],
                                     "audit_status": "approved"}]})
    selected = legacy_svc.select_ontology("wayfair", "ecommerce")["ontology"]["data_json"]
    assert [t["name"] for t in selected["terms"]] == ["站点"]  # pending Non-WC Hub not leaked

    # Audit the new term individually + tag its scene -> immediately visible in both search_nodes and legacy /select_ontology!
    new_term = by_key[make_node_key("term", "Non-WC Hub")]
    node_svc.audit_nodes({"items": [{"node_id": new_term["node_id"], "revision": new_term["revision"],
                                     "audit_status": "approved", "scenes": ["positioning"]}]})
    selected2 = legacy_svc.select_ontology("wayfair", "ecommerce")["ontology"]["data_json"]
    assert "Non-WC Hub" in [t["name"] for t in selected2["terms"]]

    # Search with usage='retrieval' + scene='positioning' pins exact alias Non-WC Hub first and excludes rules/manifest.
    searched = node_svc.search_nodes(client="wayfair", product="ecommerce",
                                     query="Chosen Positioning Guidance: Non-WC Hub 是什么意思",
                                     usage="retrieval", scene="positioning")
    assert searched["scope"] == "client_product" and searched["fallback"] is False
    assert searched["items"][0]["name"] == "Non-WC Hub"
    assert searched["items"][0]["match_source"] == "exact_alias"
    assert all(item["node_type"] != "rule" for item in searched["items"])

    # Search with a different scene excludes scene-specific Non-WC Hub while keeping generic (scenes=[]) nodes.
    other_scene = node_svc.search_nodes(client="wayfair", product="ecommerce",
                                        query="Non-WC Hub 订单状态", usage="retrieval", scene="after_sales")
    assert all(item["name"] != "Non-WC Hub" for item in other_scene["items"])


def test_node_http_routes_crud_dependency_guard_and_search():
    store = ConvergedMemoryStore()
    app = FastAPI()
    register_ontology_routes(app)
    app.dependency_overrides[get_service] = lambda: OntologyService(store, node_repo=store)
    app.dependency_overrides[get_node_service] = lambda: OntologyNodeService(store)
    client = TestClient(app)

    # Create first object_type without existing ontology_id -> auto-creates ontology_id + manifest.
    r1 = client.post("/upsert_ontology_node", json={
        "node_type": "object_type", "client": "wayfair", "product": "ecommerce", "ontology_name": "Wayfair 节点测试",
        "audit_status": "approved",
        "data_json": {"name": "Hub", "alias_name": ["中心仓"], "description": "枢纽仓",
                      "identity": ["hub_id"], "attributes": [{"name": "hub_id", "data_type": "string"}]},
    })
    assert r1.status_code == 200
    n1 = r1.json()["node"]
    oid = n1["ontology_id"]
    assert n1["usages"] == ["retrieval", "answer_context"]

    # Add a rule referencing Hub (default usage = answer_policy).
    r2 = client.post("/upsert_ontology_node", json={
        "node_type": "rule", "client": "wayfair", "product": "ecommerce", "ontology_id": oid,
        "audit_status": "approved",
        "data_json": {"name": "定位费上限", "description": "整车上限", "condition": "整车", "effect": "非西海岸800",
                      "severity": "hard", "applies_to": ["Hub"]},
    })
    assert r2.status_code == 200
    n2 = r2.json()["node"]
    assert n2["usages"] == ["answer_policy"]

    # Deleting Hub without force=true is blocked by rule dependency (409).
    blocked = client.post("/delete_ontology_node", json={"node_id": n1["node_id"]})
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "ONTOLOGY_NODE_DEPENDENCY"

    # Search retrieval nodes attaches linked rule summary to Hub!
    sr = client.post("/search_ontology_nodes", json={
        "client": "wayfair", "product": "ecommerce", "query": "中心仓是什么", "usage": "retrieval", "include_linked": True,
    })
    assert sr.status_code == 200
    items = sr.json()["items"]
    assert items[0]["name"] == "Hub"
    assert items[0]["linked"][0]["name"] == "定位费上限"

    # Global cross-client pending queue works with app=all & audit_status=all.
    listed = client.post("/list_ontology_nodes", params={"app": "all", "audit_status": "all", "usage": "answer_policy"})
    assert listed.status_code == 200
    assert listed.json()["total"] == 1 and listed.json()["items"][0]["node_id"] == n2["node_id"]
    # Default omits data_json; include_document=true attaches each node's full body.
    assert "data_json" not in listed.json()["items"][0]
    with_body = client.post("/list_ontology_nodes", params={
        "app": "all", "audit_status": "all", "usage": "answer_policy", "include_document": "true"})
    assert with_body.status_code == 200
    body_node = with_body.json()["items"][0]
    assert body_node["node_id"] == n2["node_id"]
    assert body_node["data_json"] == n2["data_json"]
    openapi_params = client.get("/openapi.json").json()["paths"]["/list_ontology_nodes"]["post"]["parameters"]
    assert next(p for p in openapi_params if p["name"] == "include_document")["schema"]["default"] is False

    # Force delete Hub succeeds and soft-deletes.
    deleted = client.post("/delete_ontology_node", json={"node_id": n1["node_id"], "force": True})
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True


# ------------------------------------------------------------------
# 3. Mocked SQL tests for OntologyNodeRepository & backfill CLI
# ------------------------------------------------------------------
def test_node_repository_sql_transaction_and_backfill_cli(capsys):
    seed = json.loads((ROOT / "resources/ontology/global_base.v1.json").read_text(encoding="utf-8"))
    oid = "a" * 32
    cursor = Mock(rowcount=1)
    cursor.fetchall.side_effect = [
        [{"ontology_id": oid, "client": "", "product": "", "app": "", "name": seed["name"],
          "status": "active", "audit_status": "approved", "del_flag": 0, "data_json": json.dumps(seed, ensure_ascii=False)}],
    ]
    cursor.fetchone.return_value = {"cnt": 0}
    conn = Mock()
    conn.cursor.return_value = cursor
    connector = Mock()
    connector.get_connection.return_value = conn

    repo = OntologyNodeRepository(connector)
    code = backfill_main(["--dry-run"], repo=repo)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["success"] is True and out["migrated_bundles"] == 1 and out["roundtrip_verified"] == 1
    conn.commit.assert_not_called()


# ------------------------------------------------------------------
# 4. Hierarchy levels (shortest-path BFS, multi-path, cycle) & search upgrades
# ------------------------------------------------------------------
def _make_node(nid, oid, ntype, name, data_json, parent_ids=None, usages=None):
    return OntologyNodeRow(
        node_id=nid, ontology_id=oid, client="wayfair", product="", app="",
        node_type=ntype, node_key=make_node_key(ntype, name), name=name,
        alias_name=list(data_json.get("alias_name", [])), description=data_json.get("description", ""),
        data_json=data_json, usages=list(usages or ["retrieval", "answer_context"]), scenes=[],
        content_hash="0" * 64, status="active", audit_status="approved", revision=1,
        create_time="2026-12-10 00:00:00.000", update_time="2026-12-10 00:00:00.000",
        del_flag=0, id=1, parent_node_ids=list(parent_ids or []), hierarchy_level=0,
    )


def test_compute_hierarchy_levels_shortest_path_and_cycle_safe():
    oid = "f" * 32
    # Platform (0) -> Site (1) -> App (via Site=2, via Platform directly=1 => min=1!) -> Term GC (2)
    n_plat = _make_node("1" * 32, oid, "object_type", "Platform", {"name": "Platform", "attributes": []})
    n_site = _make_node("2" * 32, oid, "object_type", "Site", {"name": "Site", "attributes": []})
    n_app = _make_node("3" * 32, oid, "object_type", "Application", {"name": "Application", "attributes": []})
    n_term = _make_node("4" * 32, oid, "term", "GC Portal", {"name": "GC Portal", "refers_to": "Application"})
    r1 = _make_node("5" * 32, oid, "relation", "r1", {"subject": "Site", "predicate": "belongs_to", "object": "Platform"})
    r2 = _make_node("6" * 32, oid, "relation", "r2", {"subject": "Application", "predicate": "belongs_to", "object": "Site"})
    r3 = _make_node("7" * 32, oid, "relation", "r3", {"subject": "Application", "predicate": "belongs_to", "object": "Platform"})
    # Pure cycle: A <-> B without external root -> must terminate cleanly with level 0/1.
    cyc_a = _make_node("8" * 32, oid, "object_type", "CycleA", {"name": "CycleA", "attributes": []}, parent_ids=["9" * 32])
    cyc_b = _make_node("9" * 32, oid, "object_type", "CycleB", {"name": "CycleB", "attributes": []}, parent_ids=["8" * 32])

    levels = compute_hierarchy_levels([n_plat, n_site, n_app, n_term, r1, r2, r3, cyc_a, cyc_b])
    assert levels[n_plat.node_id] == 0
    assert levels[n_site.node_id] == 1
    assert levels[n_app.node_id] == 1   # min(direct=1, via Site=2) == 1
    assert levels[n_term.node_id] == 2  # child of Application (1+1=2)
    assert levels[cyc_a.node_id] == 0 and levels[cyc_b.node_id] == 1


def test_search_nodes_multi_usage_level_filter_version_cache_and_wide_valueset_guard():
    store = ConvergedMemoryStore()
    node_svc = OntologyNodeService(store)

    # Root object (level 0)
    r_root = node_svc.upsert_node({
        "node_type": "object_type", "client": "wayfair", "ontology_name": "Wayfair 定位",
        "audit_status": "approved",
        "data_json": {"name": "PositioningService", "alias_name": ["定位服务"], "description": "库存前置服务",
                      "identity": ["id"], "attributes": [{"name": "id", "data_type": "string"}]},
    })["node"]
    oid = r_root["ontology_id"]
    assert r_root["hierarchy_level"] == 0

    # Child term with explicit parent_node_ids + refers_to (level 1)
    r_term = node_svc.upsert_node({
        "node_type": "term", "client": "wayfair", "ontology_id": oid, "audit_status": "approved",
        "parent_node_ids": [r_root["node_id"]],
        "data_json": {"name": "Non-WC Hub", "alias_name": ["非西海岸枢纽"], "description": "非西海岸枢纽仓",
                      "refers_to": "PositioningService"},
    })["node"]
    assert r_term["hierarchy_level"] == 1

    # Wide value_set (5 values, usage = answer_context only!)
    r_vs = node_svc.upsert_node({
        "node_type": "value_set", "client": "wayfair", "ontology_id": oid, "audit_status": "approved",
        "usages": ["answer_context"],
        "data_json": {"name": "StageCode", "alias_name": ["阶段码"], "description": "流程阶段",
                      "values": [
                          {"value": "S0", "label": "需求选择"}, {"value": "S1", "label": "资格预审"},
                          {"value": "S2", "label": "资料准备"}, {"value": "S3", "label": "门户提交"},
                          {"value": "S4", "label": "预审驳回"},
                      ]},
    })["node"]
    assert r_vs["usages"] == ["answer_context"]

    # 1. Multi-usage OR returns both retrieval & answer_context, with accurate `retrievable` flag!
    res = node_svc.search_nodes(client="wayfair", query="", usages=["retrieval", "answer_context"], top_k=500)
    assert res["not_modified"] is False and res["bundle_version"] is not None
    by_name = {i["name"]: i for i in res["items"]}
    assert by_name["Non-WC Hub"]["retrievable"] is True and by_name["Non-WC Hub"]["hierarchy_level"] == 1
    assert by_name["StageCode"]["retrievable"] is False
    # Wide value_set (>3 values) without query keeps only set name/alias in strong_aliases (not all 5 enum labels!)
    assert set(by_name["StageCode"]["strong_aliases"]) == {"StageCode", "阶段码"}
    # Term's linked includes its explicit/refers_to parent PositioningService!
    assert any(l["name"] == "PositioningService" for l in by_name["Non-WC Hub"]["linked"])

    # 2. Query matching a specific enum value narrows wide value_set strong_aliases to ONLY that matched value!
    res_s4 = node_svc.search_nodes(client="wayfair", query="S4 预审驳回怎么办", usages=["answer_context"])
    assert res_s4["items"][0]["name"] == "StageCode"
    assert "预审驳回" in res_s4["items"][0]["strong_aliases"]
    assert "需求选择" not in res_s4["items"][0]["strong_aliases"]

    # 3. min_level / max_level filtering works!
    lvl1 = node_svc.search_nodes(client="wayfair", query="", usages=["retrieval"], min_level=1, max_level=1)
    assert [i["name"] for i in lvl1["items"]] == ["Non-WC Hub"]

    # 4. Version short-circuit returns not_modified=True with empty items!
    cached = node_svc.search_nodes(client="wayfair", query="", usages=["retrieval"],
                                   if_none_match_version=res["bundle_version"])
    assert cached["not_modified"] is True and cached["items"] == []
    assert cached["bundle_version"] == res["bundle_version"]


class _FakeEmbedder:
    def __init__(self, vectors, model="text-embedding-v3", dimension=4, fail_on=None):
        self.vectors = vectors
        self.model = model
        self.dimension = dimension
        self.fail_on = fail_on
        self.calls = []

    def text2embedding(self, text):
        self.calls.append(text)
        if self.fail_on and self.fail_on(text):
            raise RuntimeError("dashscope timeout")
        if isinstance(text, list):
            return [self._vec(t) for t in text]
        return self._vec(text)

    def _vec(self, t):
        for key, vec in self.vectors.items():
            if key in t:
                return vec
        return [0.0, 0.0, 0.0, 1.0]


def test_embedding_pack_unpack_and_vector_search_with_cache_and_fail_open():
    from collections import OrderedDict
    import numpy as np
    from kdb.retrieval.ontology.nodes import (
        compute_vector_scores, normalize_and_pack_embedding, normalize_embedding_vector, unpack_embedding,
    )

    packed = normalize_and_pack_embedding([3.0, 4.0, 0.0, 0.0])
    assert packed is not None and len(packed) == 16
    unpacked = unpack_embedding(packed, expected_dim=4)
    assert unpacked is not None and np.allclose(unpacked, [0.6, 0.8, 0.0, 0.0], atol=1e-6)
    assert unpack_embedding(packed, expected_dim=8) is None

    store = ConvergedMemoryStore()
    node_svc_init = OntologyNodeService(store)
    n1 = node_svc_init.upsert_node({
        "node_type": "term", "client": "wayfair", "ontology_name": "Wayfair", "audit_status": "approved",
        "data_json": {"name": "Non-WC Hub", "alias_name": ["非西海岸枢纽"], "description": "中部或东海岸枢纽仓"},
    })["node"]
    oid = n1["ontology_id"]
    n2 = node_svc_init.upsert_node({
        "node_type": "term", "client": "wayfair", "ontology_id": oid, "audit_status": "approved",
        "data_json": {"name": "SPO", "alias_name": ["小包订单"], "description": "小件包裹履约"},
    })["node"]

    # Attach persisted unit embeddings to the two stored rows.
    store.nodes[n1["node_id"]].embedding = normalize_and_pack_embedding([1.0, 0.0, 0.0, 0.0])
    store.nodes[n1["node_id"]].embedding_model = "text-embedding-v3:4"
    store.nodes[n1["node_id"]].embedding_content_hash = n1["content_hash"]
    store.nodes[n2["node_id"]].embedding = normalize_and_pack_embedding([0.0, 1.0, 0.0, 0.0])
    store.nodes[n2["node_id"]].embedding_model = "text-embedding-v3:4"
    store.nodes[n2["node_id"]].embedding_content_hash = n2["content_hash"]

    embedder = _FakeEmbedder({"运费补贴": [0.95, 0.05, 0.0, 0.0], "东岸仓": [0.95, 0.05, 0.0, 0.0], "小包裹": [0.05, 0.95, 0.0, 0.0]})
    cache = OrderedDict()
    svc = OntologyNodeService(store, embedder=embedder, vector_cache=cache)

    # Pure semantic query (zero lexical overlap with Non-WC Hub) hits via vector recall!
    res = svc.search_nodes(client="wayfair", query="运费补贴规则", usages=["retrieval"])
    assert res["items"][0]["name"] == "Non-WC Hub"
    assert res["items"][0]["match_source"] == "vector"
    assert len(embedder.calls) == 1
    assert len(cache) == 1

    # Query with both lexical overlap and vector alignment yields hybrid match_source!
    res_hybrid = svc.search_nodes(client="wayfair", query="东岸仓怎么收费", usages=["retrieval"])
    assert res_hybrid["items"][0]["name"] == "Non-WC Hub"
    assert res_hybrid["items"][0]["match_source"] == "hybrid"

    # Second query against same bundle_version reuses cached matrix entry.
    res2 = svc.search_nodes(client="wayfair", query="小包裹发货", usages=["retrieval"])
    assert res2["items"][0]["name"] == "SPO"
    assert len(cache) == 1 and len(embedder.calls) == 3

    # Direct compute_vector_scores matches expected cosine.
    scores = compute_vector_scores(
        normalize_embedding_vector([1.0, 0.0, 0.0, 0.0]),
        [store.nodes[n1["node_id"]], store.nodes[n2["node_id"]]],
        bundle_version=res["bundle_version"], model_id="text-embedding-v3:4", cache=cache,
    )
    assert scores[n1["node_id"]] > 0.99 and abs(scores[n2["node_id"]]) < 1e-6

    # Fail-open when embedder times out: lexical / exact_alias still succeeds without raising!
    failing = _FakeEmbedder({}, fail_on=lambda _: True)
    svc_fail = OntologyNodeService(store, embedder=failing, vector_cache=OrderedDict())
    res_fallback = svc_fail.search_nodes(client="wayfair", query="Non-WC Hub 费用", usages=["retrieval"])
    assert res_fallback["items"][0]["name"] == "Non-WC Hub"
    assert res_fallback["items"][0]["match_source"] == "exact_alias"

    # When no nodes have persisted embeddings, embedder is never called.
    store.nodes[n1["node_id"]].embedding = None
    store.nodes[n2["node_id"]].embedding = None
    unused_embedder = _FakeEmbedder({})
    svc_no_vec = OntologyNodeService(store, embedder=unused_embedder, vector_cache=OrderedDict())
    res_lex = svc_no_vec.search_nodes(client="wayfair", query="SPO 流程", usages=["retrieval"])
    assert res_lex["items"][0]["name"] == "SPO"
    assert unused_embedder.calls == []


def test_node_repository_embedding_persistence_skip_failopen_and_backfill_cli(capsys):
    from datetime import datetime
    import json
    from kdb.entrypoints.cli.tools.ontology_backfill_nodes import main as backfill_main
    from kdb.retrieval.ontology.node_repository import OntologyNodeRepository
    from kdb.retrieval.ontology.nodes import OntologyNodeRow, validate_single_node

    # 1. Repository compute helper skips manifest, batches <=10, and fails open per batch.
    batch_sizes = []

    class _BatchTrackEmbedder(_FakeEmbedder):
        def text2embedding(self, text):
            batch_sizes.append(len(text) if isinstance(text, list) else 1)
            return super().text2embedding(text)

    # 12 business specs + 1 manifest -> batches of [10, 2]
    emb = _BatchTrackEmbedder({}, dimension=4, fail_on=lambda t: isinstance(t, list) and len(t) == 2)
    repo = OntologyNodeRepository(connector=None, embedder=emb)
    specs = [{"node_key": "manifest:__root__", "node_type": "manifest", "name": "M", "content_hash": "h0"}]
    for i in range(12):
        specs.append({
            "node_key": f"term:t{i}", "node_type": "term", "name": f"T{i}",
            "alias_name": [], "description": f"desc {i}", "data_json": {"name": f"T{i}", "description": f"desc {i}"},
            "content_hash": f"hash{i}",
        })
    out = repo._compute_embeddings_for_specs(specs)
    assert batch_sizes == [10, 2]
    assert "manifest:__root__" not in out
    assert all(out[f"term:t{i}"][0] is not None and out[f"term:t{i}"][1] == "text-embedding-v3:4" for i in range(10))
    # Failed second batch fails open to (None, "", "") instead of raising.
    assert out["term:t10"] == (None, "", "") and out["term:t11"] == (None, "", "")

    # 2. _needs_embedding skips when content_hash & model match, recomputes on content/model change or NULL.
    blob = out["term:t0"][0]
    assert repo._needs_embedding(blob, "text-embedding-v3:4", "hash0", "hash0", "term") is False
    assert repo._needs_embedding(blob, "text-embedding-v3:4", "hash0", "hash_new", "term") is True
    assert repo._needs_embedding(blob, "text-embedding-v2:4", "hash0", "hash0", "term") is True
    assert repo._needs_embedding(None, "", "", "hash0", "term") is True
    assert repo._needs_embedding(None, "", "", "h0", "manifest") is False

    # 3. backfill_embeddings enforces batch_size <= 10, skips up-to-date rows, updates stale/NULL rows via CLI.
    stored_rows = {}
    for i in range(12):
        nid = f"{i:032x}"
        is_fresh = i < 2
        stored_rows[nid] = {
            "id": i + 1, "node_id": nid, "ontology_id": "a" * 32, "client": "wayfair", "product": "", "app": "",
            "node_type": "term", "node_key": f"term:t{i}", "name": f"T{i}", "alias_name": "[]",
            "description": f"desc {i}", "data_json": json.dumps({"name": f"T{i}", "description": f"desc {i}"}),
            "usages": '["retrieval"]', "scenes": "[]", "parent_node_ids": "[]", "hierarchy_level": 0,
            "content_hash": f"hash{i}",
            "embedding": blob if is_fresh else None,
            "embedding_model": "text-embedding-v3:4" if is_fresh else "",
            "embedding_content_hash": f"hash{i}" if is_fresh else "",
            "status": "active", "audit_status": "approved", "revision": 1,
            "create_time": datetime(2026, 12, 10, 0, 0, 0), "update_time": datetime(2026, 12, 10, 0, 0, 0), "del_flag": 0,
        }

    written_updates = []

    class _FakeCursor:
        def execute(self, sql, params=()):
            written_updates.append((sql, params))
            if "SET `embedding` = %s" in sql:
                packed, mid, chash, nid = params
                stored_rows[nid]["embedding"] = packed
                stored_rows[nid]["embedding_model"] = mid
                stored_rows[nid]["embedding_content_hash"] = chash

    cli_batch_sizes = []

    class _CliEmbedder(_FakeEmbedder):
        def text2embedding(self, text):
            cli_batch_sizes.append(len(text) if isinstance(text, list) else 1)
            return super().text2embedding(text)

    cli_repo = OntologyNodeRepository(connector=None, embedder=_CliEmbedder({}, dimension=4))
    cli_repo._read = lambda sql, params: list(stored_rows.values())
    cli_repo._tx = lambda fn: fn(_FakeCursor())

    # Pass --batch-size 50 -> must cap at 10! 10 pending nodes -> 1 batch of 10, 2 skipped.
    rc = backfill_main(["--backfill-embeddings", "--batch-size", "50"], repo=cli_repo)
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["success"] is True
    assert payload["batch_size"] == 10
    assert payload["skipped_up_to_date"] == 2
    assert payload["pending_nodes"] == 10
    assert payload["updated_nodes"] == 10
    assert payload["failed_nodes"] == 0
    assert cli_batch_sizes == [10]
    assert all(r["embedding"] is not None for r in stored_rows.values())

    # Running a second time is idempotent -> 0 pending, 0 embedder calls!
    rc2 = backfill_main(["--backfill-embeddings"], repo=cli_repo)
    assert rc2 == 0
    payload2 = json.loads(capsys.readouterr().out)
    assert payload2["pending_nodes"] == 0 and payload2["updated_nodes"] == 0
    assert cli_batch_sizes == [10]


def test_lifted_limits_support_over_500_terms_and_large_search_top_k():
    store = ConvergedMemoryStore()
    svc = OntologyNodeService(store)
    obj = svc.upsert_node({
        "node_type": "object_type", "client": "wayfair", "ontology_name": "Wayfair",
        "audit_status": "approved",
        "data_json": {"name": "Order", "identity": ["order_id"],
                      "attributes": [{"name": "order_id", "data_type": "string"}]},
    })["node"]
    oid = obj["ontology_id"]
    for i in range(520):
        svc.upsert_node({
            "node_type": "term", "client": "wayfair", "ontology_id": oid, "audit_status": "approved",
            "data_json": {"name": f"Term{i}", "description": f"业务概念说明 {i}", "refers_to": "Order"},
        })
    legacy = store.legacy[oid]
    assert len(legacy.data_json["terms"]) == 520
    res = svc.search_nodes(client="wayfair", query="", usages=["retrieval"], top_k=2000)
    assert res["total_candidates"] == 521
    assert len(res["items"]) == 521
