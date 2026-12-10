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
from kdb.retrieval.ontology.nodes import (OntologyNodeRow, aggregate_legacy_document, decompose_document,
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
            if f.get("q"):
                q = f["q"].lower()
                hay = (n.name + " " + n.description + " " + " ".join(n.alias_name)).lower()
                if q not in hay:
                    continue
            rows.append(n)
        rows.sort(key=lambda r: (r.update_time, r.id), reverse=True)
        start = f["offset"]
        return deepcopy(rows[start:start + f["limit"]]), len(rows)

    def select_scope_nodes(self, client="", product="", app="", name=None, usage=None, scene=None, node_types=None):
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
            return None, [], []
        def rank(item):
            _, ns = item
            r = ns[0]
            return (4 * bool(client and app and r.client == client and r.app == app)
                    + 2 * bool(client and r.client == client)
                    + bool(product and r.product == product), not r.product, max(x.update_time for x in ns))
        _, all_approved = max(groups.items(), key=rank)
        all_approved = sorted(all_approved, key=lambda x: x.id)
        allowed = set(node_types) if node_types else {"object_type", "relation", "value_set", "rule", "term"}
        filtered = [n for n in all_approved if n.node_type in allowed
                    and (not usage or usage in n.usages)
                    and (not scene or not n.scenes or nfkc_casefold(scene) in {nfkc_casefold(s) for s in n.scenes})]
        return deepcopy(all_approved[0]), deepcopy(filtered), deepcopy(all_approved)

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
