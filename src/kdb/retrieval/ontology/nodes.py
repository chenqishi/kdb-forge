"""Pure ontology-node decomposition, validation, legacy aggregation, and lexical search."""
from collections import OrderedDict, deque
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
import math
import re
from typing import Any, Dict, List, Literal, Optional, Sequence, Set, Tuple

import numpy as np

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .errors import (OntologyError, ONTOLOGY_BAD_REQUEST, ONTOLOGY_RESERVED_FIELD,
                     ONTOLOGY_VALIDATION_FAILED)
from .models import (AliasList, ExampleList, MAX_ALIASES_PER_NODE, ObjectType, Relation, Rule,
                     Term, ValueSet)
from .schema import (BUSINESS_NODE_TYPES, DEFAULT_USAGES_BY_NODE_TYPE, MANIFEST_NODE_KEY,
                     NODE_TYPES, SCHEMA_VERSION, USAGE_VALUES)
from .validation import (ValidationIssue, _combinations, _fail, _reserved, _strip, _unique,
                         compact_json, document_size, nfkc_casefold, pydantic_issues, validate_document)

COLLECTION_TO_NODE_TYPE = (
    ("object_types", "object_type"),
    ("relations", "relation"),
    ("value_sets", "value_set"),
    ("rules", "rule"),
    ("terms", "term"),
)
NODE_TYPE_TO_COLLECTION = {node_type: coll for coll, node_type in COLLECTION_TO_NODE_TYPE}
MANIFEST_FIELDS = (
    "schema_version", "name", "alias_name", "description", "client", "product",
    "language", "definition", "examples", "llm_hints", "extensions",
)
_SHORT_ASCII_RE = re.compile(r"^[a-z0-9]{1,3}$")
_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]")
_SPACE_HYPHEN_RE = re.compile(r"[\s\-_]+")
_NODE_ID_RE = re.compile(r"^[0-9a-f]{32}$")
CHILD_TO_PARENT_PREDICATES = frozenset({
    "belongs_to", "part_of", "subclass_of", "is_a", "child_of", "located_in",
    "classified_by_domain", "classified_by_platform", "classified_by_site", "classified_by_stage",
})
PARENT_TO_CHILD_PREDICATES = frozenset({
    "contains", "has_part", "owns", "includes", "has_group", "has_child",
})


class ManifestData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    schema_version: Literal["1.0"] = SCHEMA_VERSION
    name: str = Field(min_length=1, max_length=255)
    alias_name: AliasList = Field(default_factory=list, max_length=MAX_ALIASES_PER_NODE)
    description: str = Field(default="", max_length=2048)
    client: str = Field(default="", max_length=64, pattern=r"^([a-z0-9][a-z0-9_.-]{0,63})?$")
    product: str = Field(default="", max_length=64, pattern=r"^([a-z0-9][a-z0-9_.-]{0,63})?$")
    language: str = Field(default="zh-CN", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    definition: str = Field(default="", max_length=4096)
    examples: ExampleList = Field(default_factory=list, max_length=20)
    llm_hints: Dict[str, Any] = Field(default_factory=dict)
    extensions: Dict[str, Any] = Field(default_factory=dict)


NODE_MODELS = {
    "object_type": ObjectType,
    "relation": Relation,
    "value_set": ValueSet,
    "rule": Rule,
    "term": Term,
    "manifest": ManifestData,
}


@dataclass
class OntologyNodeRow:
    node_id: str
    ontology_id: str
    client: str
    product: str
    app: str
    node_type: str
    node_key: str
    name: str
    alias_name: List[str]
    description: str
    data_json: Dict[str, Any]
    usages: List[str]
    scenes: List[str]
    content_hash: str
    status: str
    audit_status: str
    revision: int
    create_time: str
    update_time: str
    del_flag: int = 0
    id: int = 0
    parent_node_ids: List[str] = field(default_factory=list)
    hierarchy_level: int = 0
    embedding: Optional[bytes] = None
    embedding_model: str = ""
    embedding_content_hash: str = ""


@dataclass(frozen=True)
class ValidatedNode:
    node_type: str
    node_key: str
    name: str
    alias_name: List[str]
    description: str
    data_json: Dict[str, Any]
    usages: List[str]
    scenes: List[str]
    content_hash: str
    parent_node_ids: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class AggregatedLegacyRow:
    ontology_id: str
    client: str
    product: str
    app: str
    name: str
    alias_name: List[str]
    description: str
    data_json: Dict[str, Any]
    status: str
    audit_status: str
    document_bytes: int
    pruned_node_keys: Tuple[str, ...] = field(default_factory=tuple)


def make_node_key(node_type: str, name: str) -> str:
    if node_type == "manifest":
        return MANIFEST_NODE_KEY
    return "%s:%s" % (node_type, nfkc_casefold(name.strip()))


def compute_content_hash(data_json: Dict[str, Any]) -> str:
    canonical = json.dumps(data_json, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def normalize_usages(node_type: str, usages: Optional[Sequence[str]] = None, location: str = "body") -> List[str]:
    if usages is None:
        return list(DEFAULT_USAGES_BY_NODE_TYPE[node_type])
    if not isinstance(usages, (list, tuple)) or not usages:
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "usages 必须为非空用途数组",
                            [{"path": location + ".usages", "reason": "invalid_type", "message": "usages 不能为空"}])
    normalized: List[str] = []
    seen: Set[str] = set()
    for i, item in enumerate(usages):
        if not isinstance(item, str) or item.strip() not in USAGE_VALUES:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "usages 包含不支持的用途",
                                [{"path": "%s.usages[%s]" % (location, i), "reason": "invalid_enum_value",
                                  "message": "usages 仅允许 %s" % "、".join(USAGE_VALUES)}])
        val = item.strip()
        if val not in seen:
            seen.add(val)
            normalized.append(val)
    return normalized


def normalize_scenes(scenes: Optional[Sequence[str]] = None, location: str = "body") -> List[str]:
    if scenes is None:
        return []
    if not isinstance(scenes, (list, tuple)) or len(scenes) > 50:
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "scenes 必须为长度不超过 50 的字符串数组",
                            [{"path": location + ".scenes", "reason": "invalid_type", "message": "scenes 不合法"}])
    normalized: List[str] = []
    seen: Set[str] = set()
    for i, item in enumerate(scenes):
        if not isinstance(item, str) or not 1 <= len(item.strip()) <= 64:
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "scenes 元素必须为 1–64 字符字符串",
                                [{"path": "%s.scenes[%s]" % (location, i), "reason": "invalid_type",
                                  "message": "scene 长度须在 1–64 之间"}])
        val = item.strip()
        key = nfkc_casefold(val)
        if key not in seen:
            seen.add(key)
            normalized.append(val)
    return normalized


def normalize_parent_node_ids(parent_node_ids: Optional[Sequence[str]] = None,
                              location: str = "body") -> List[str]:
    if parent_node_ids is None:
        return []
    if not isinstance(parent_node_ids, (list, tuple)) or len(parent_node_ids) > 20:
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "parent_node_ids 必须为长度不超过 20 的节点 ID 数组",
                            [{"path": location + ".parent_node_ids", "reason": "invalid_type",
                              "message": "parent_node_ids 不合法"}])
    normalized: List[str] = []
    seen: Set[str] = set()
    for i, item in enumerate(parent_node_ids):
        if not isinstance(item, str) or not _NODE_ID_RE.fullmatch(item.strip()):
            raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "parent_node_ids 元素必须为 32 位小写十六进制 node_id",
                                [{"path": "%s.parent_node_ids[%s]" % (location, i), "reason": "invalid_pattern",
                                  "message": "非法 node_id"}])
        val = item.strip()
        if val not in seen:
            seen.add(val)
            normalized.append(val)
    return normalized


def _parse_json_object(raw: Any, field_name: str = "data_json") -> Dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, RecursionError):
            _fail([ValidationIssue(field_name, "invalid_json", field_name + " 不是合法 JSON")])
    if not isinstance(raw, dict):
        _fail([ValidationIssue(field_name, "invalid_type", field_name + " 必须是 JSON 对象")])
    return raw


def validate_single_node(node_type: str, raw_data: Any, usages: Optional[Sequence[str]] = None,
                         scenes: Optional[Sequence[str]] = None,
                         parent_node_ids: Optional[Sequence[str]] = None) -> ValidatedNode:
    if node_type not in NODE_TYPES:
        raise OntologyError(ONTOLOGY_BAD_REQUEST, 400, "node_type 必须是 %s" % "、".join(NODE_TYPES),
                            [{"path": "body.node_type", "reason": "invalid_enum_value", "message": "非法节点类型"}])
    norm_usages = normalize_usages(node_type, usages)
    norm_scenes = normalize_scenes(scenes)
    norm_parents = normalize_parent_node_ids(parent_node_ids)
    raw = _parse_json_object(raw_data, "data_json")
    issues: List[ValidationIssue] = []
    try:
        _reserved(raw, issues)
        stripped = _strip(raw)
    except RecursionError:
        _fail([ValidationIssue("$", "invalid_json", "JSON 嵌套超出可处理深度")])
    reserved = bool(issues)
    model_cls = NODE_MODELS[node_type]
    try:
        model = model_cls.model_validate(stripped)
    except ValidationError as exc:
        _fail(issues + pydantic_issues(exc.errors(include_url=False)), reserved)
    data = model.model_dump(exclude_none=True)
    # Check per-node free-form field byte limits.
    for field_name in ("llm_hints", "extensions"):
        if field_name in data:
            limit = 64 * 1024 if node_type == "manifest" else 16 * 1024
            if document_size(data[field_name]) > limit:
                issues.append(ValidationIssue(field_name, "too_long", "%s 序列化不能超过 %s 字节" % (field_name, limit)))
    if "alias_name" in data:
        _unique(data["alias_name"], "", "alias_name", issues, alias=True)
    if node_type == "object_type":
        _unique(data["attributes"], "name", "attributes", issues)
        for j, attr in enumerate(data["attributes"]):
            _unique(attr.get("alias_name", []), "", "attributes[%s].alias_name" % j, issues, alias=True)
        attr_keys = {nfkc_casefold(a["name"]) for a in data["attributes"]}
        for j, ident in enumerate(data["identity"]):
            if nfkc_casefold(ident) not in attr_keys:
                issues.append(ValidationIssue("identity[%s]" % j, "unresolved_reference", "identity 引用属性不存在：%s" % ident))
        _combinations({"object_types": [data]}, issues)
    elif node_type == "value_set":
        _unique(data["values"], "value", "values", issues)
        for j, val in enumerate(data["values"]):
            _unique(val.get("alias_name", []), "", "values[%s].alias_name" % j, issues, alias=True)
    if issues:
        _fail(issues, reserved)
    name = data["name"]
    node_key = make_node_key(node_type, name)
    if len(node_key.encode("utf-8")) > 512 or len(node_key) > 191:
        _fail([ValidationIssue("name", "too_long", "节点逻辑键超过 191 字符限制")])
    return ValidatedNode(
        node_type=node_type,
        node_key=node_key,
        name=name,
        alias_name=list(data.get("alias_name", [])),
        description=data.get("description", ""),
        data_json=data,
        usages=norm_usages,
        scenes=norm_scenes,
        content_hash=compute_content_hash(data),
        parent_node_ids=norm_parents,
    )


def compute_hierarchy_levels(nodes: Sequence[OntologyNodeRow]) -> Dict[str, int]:
    """Compute shortest-path hierarchy_level (roots=0, min across all paths) via multi-source BFS."""
    alive = [n for n in nodes if not n.del_flag]
    levels: Dict[str, int] = {}
    concept_nodes = [n for n in alive if n.node_type in ("object_type", "value_set", "term", "rule")]
    by_id = {n.node_id: n for n in concept_nodes}
    by_key = {n.node_key: n for n in concept_nodes}
    adj: Dict[str, List[str]] = {n.node_id: [] for n in concept_nodes}
    indeg: Dict[str, int] = {n.node_id: 0 for n in concept_nodes}
    edge_set: Set[Tuple[str, str]] = set()

    def add_edge(parent_id: str, child_id: str):
        if parent_id == child_id or parent_id not in by_id or child_id not in by_id:
            return
        pair = (parent_id, child_id)
        if pair not in edge_set:
            edge_set.add(pair)
            adj[parent_id].append(child_id)
            indeg[child_id] += 1

    explicit_children: Set[str] = set()
    for node in concept_nodes:
        valid_parents = [pid for pid in (node.parent_node_ids or []) if pid in by_id and pid != node.node_id]
        if valid_parents:
            explicit_children.add(node.node_id)
            for pid in valid_parents:
                add_edge(pid, node.node_id)

    # Auto-derive hierarchy edges for nodes without explicit parent_node_ids.
    for rel in alive:
        if rel.node_type != "relation":
            continue
        pred = str(rel.data_json.get("predicate", "")).strip()
        subj = by_key.get(make_node_key("object_type", rel.data_json.get("subject", "")))
        obj = by_key.get(make_node_key("object_type", rel.data_json.get("object", "")))
        if subj is None or obj is None:
            continue
        if pred in CHILD_TO_PARENT_PREDICATES and subj.node_id not in explicit_children:
            add_edge(obj.node_id, subj.node_id)
        elif pred in PARENT_TO_CHILD_PREDICATES and obj.node_id not in explicit_children:
            add_edge(subj.node_id, obj.node_id)

    for node in concept_nodes:
        if node.node_id in explicit_children:
            continue
        if node.node_type == "term" and node.data_json.get("refers_to"):
            head = str(node.data_json["refers_to"]).split(".", 1)[0]
            parent = by_key.get(make_node_key("object_type", head)) or by_key.get(make_node_key("value_set", head))
            if parent is not None:
                add_edge(parent.node_id, node.node_id)
        elif node.node_type == "rule":
            for target in node.data_json.get("applies_to", []):
                parent = by_key.get(make_node_key("object_type", target))
                if parent is not None:
                    add_edge(parent.node_id, node.node_id)
        elif node.node_type == "object_type":
            for attr in node.data_json.get("attributes", []):
                vs_name = attr.get("value_set")
                if vs_name:
                    child = by_key.get(make_node_key("value_set", vs_name))
                    if child is not None and child.node_id not in explicit_children:
                        add_edge(node.node_id, child.node_id)

    queue: deque = deque()
    for node in concept_nodes:
        if indeg[node.node_id] == 0:
            levels[node.node_id] = 0
            queue.append(node.node_id)

    def run_bfs():
        while queue:
            u = queue.popleft()
            nxt = levels[u] + 1
            for v in adj[u]:
                if v not in levels:
                    levels[v] = nxt
                    queue.append(v)

    run_bfs()
    # Deterministic fallback for pure cyclic components with no in-degree-0 root.
    for node in concept_nodes:
        if node.node_id not in levels:
            levels[node.node_id] = 0
            queue.append(node.node_id)
            run_bfs()

    for node in alive:
        if node.node_type == "manifest":
            levels[node.node_id] = 0
        elif node.node_type == "relation":
            subj = by_key.get(make_node_key("object_type", node.data_json.get("subject", "")))
            obj = by_key.get(make_node_key("object_type", node.data_json.get("object", "")))
            end_lvls = [levels[x.node_id] for x in (subj, obj) if x is not None and x.node_id in levels]
            levels[node.node_id] = (min(end_lvls) + 1) if end_lvls else 0
    return levels


def referenced_node_keys(node_type: str, data_json: Dict[str, Any]) -> List[str]:
    refs: List[str] = []
    seen: Set[str] = set()

    def add(key: str):
        if key not in seen:
            seen.add(key)
            refs.append(key)

    if node_type == "object_type":
        for attr in data_json.get("attributes", []):
            if attr.get("ref"):
                add(make_node_key("object_type", attr["ref"]))
            if attr.get("value_set"):
                add(make_node_key("value_set", attr["value_set"]))
    elif node_type == "relation":
        for f in ("subject", "object"):
            if data_json.get(f):
                add(make_node_key("object_type", data_json[f]))
    elif node_type == "rule":
        for target in data_json.get("applies_to", []):
            add(make_node_key("object_type", target))
    elif node_type == "term":
        ref = data_json.get("refers_to")
        if ref:
            head = ref.split(".", 1)[0]
            add(make_node_key("object_type", head))
            add(make_node_key("value_set", head))
    return refs


def decompose_document(doc: Dict[str, Any], ontology_id: str, app: str = "",
                       status: str = "active", audit_status: str = "pending") -> List[Dict[str, Any]]:
    """Split a validated OntologyDocument dict into lossless dops_ontology_node payloads."""
    client = doc.get("client", "") or ""
    product = doc.get("product", "") or ""
    manifest_data = {k: deepcopy(doc[k]) for k in MANIFEST_FIELDS if k in doc}
    manifest_data.setdefault("schema_version", SCHEMA_VERSION)
    manifest_data.setdefault("client", client)
    manifest_data.setdefault("product", product)
    manifest_data.setdefault("alias_name", [])
    manifest_data.setdefault("description", "")
    manifest_data.setdefault("language", "zh-CN")
    manifest_data.setdefault("definition", "")
    manifest_data.setdefault("examples", [])
    manifest_data.setdefault("llm_hints", {})
    manifest_data.setdefault("extensions", {})
    rows: List[Dict[str, Any]] = [{
        "ontology_id": ontology_id,
        "client": client,
        "product": product,
        "app": app,
        "node_type": "manifest",
        "node_key": MANIFEST_NODE_KEY,
        "name": manifest_data["name"],
        "alias_name": list(manifest_data.get("alias_name", [])),
        "description": manifest_data.get("description", ""),
        "data_json": manifest_data,
        "usages": list(DEFAULT_USAGES_BY_NODE_TYPE["manifest"]),
        "scenes": [],
        "parent_node_ids": [],
        "hierarchy_level": 0,
        "content_hash": compute_content_hash(manifest_data),
        "status": status,
        "audit_status": audit_status,
    }]
    for coll, node_type in COLLECTION_TO_NODE_TYPE:
        for item in doc.get(coll, []):
            item_copy = deepcopy(item)
            rows.append({
                "ontology_id": ontology_id,
                "client": client,
                "product": product,
                "app": app,
                "node_type": node_type,
                "node_key": make_node_key(node_type, item_copy["name"]),
                "name": item_copy["name"],
                "alias_name": list(item_copy.get("alias_name", [])),
                "description": item_copy.get("description", ""),
                "data_json": item_copy,
                "usages": list(DEFAULT_USAGES_BY_NODE_TYPE[node_type]),
                "scenes": [],
                "parent_node_ids": [],
                "hierarchy_level": 0,
                "content_hash": compute_content_hash(item_copy),
                "status": status,
                "audit_status": audit_status,
            })
    return rows


def _prune_closure(nodes: Sequence[OntologyNodeRow]) -> Tuple[List[OntologyNodeRow], List[str]]:
    """Iteratively drop nodes whose cross-node references are missing from the candidate subset."""
    kept = list(nodes)
    pruned: List[str] = []
    while True:
        classes = {nfkc_casefold(n.name): n for n in kept if n.node_type == "object_type"}
        enums = {nfkc_casefold(n.name): n for n in kept if n.node_type == "value_set"}
        attrs = {(nfkc_casefold(n.name), nfkc_casefold(a["name"]))
                 for n in kept if n.node_type == "object_type" for a in n.data_json.get("attributes", [])}
        values = {(nfkc_casefold(n.name), nfkc_casefold(v["value"]))
                  for n in kept if n.node_type == "value_set" for v in n.data_json.get("values", [])}
        next_kept: List[OntologyNodeRow] = []
        removed = False
        for node in kept:
            ok = True
            d = node.data_json
            if node.node_type == "object_type":
                for attr in d.get("attributes", []):
                    if attr.get("ref") and nfkc_casefold(attr["ref"]) not in classes:
                        ok = False
                        break
                    if attr.get("value_set") and nfkc_casefold(attr["value_set"]) not in enums:
                        ok = False
                        break
            elif node.node_type == "relation":
                ok = nfkc_casefold(d["subject"]) in classes and nfkc_casefold(d["object"]) in classes
            elif node.node_type == "rule":
                ok = all(nfkc_casefold(t) in classes for t in d.get("applies_to", []))
            elif node.node_type == "term":
                ref = d.get("refers_to")
                if ref:
                    folded = nfkc_casefold(ref)
                    found = folded in classes or folded in enums
                    if "." in ref:
                        pair = tuple(nfkc_casefold(s) for s in ref.split(".", 1))
                        found = found or pair in attrs or pair in values
                    ok = found
            if ok:
                next_kept.append(node)
            else:
                pruned.append(node.node_key)
                removed = True
        kept = next_kept
        if not removed:
            return kept, pruned


def _assemble_document(manifest: Optional[OntologyNodeRow], business_nodes: Sequence[OntologyNodeRow],
                       fallback_node: OntologyNodeRow) -> Dict[str, Any]:
    if manifest is not None:
        m = deepcopy(manifest.data_json)
    else:
        m = {
            "schema_version": SCHEMA_VERSION,
            "name": fallback_node.name,
            "alias_name": [],
            "description": "",
            "client": fallback_node.client,
            "product": fallback_node.product,
            "language": "zh-CN",
            "definition": "",
            "examples": [],
            "llm_hints": {},
            "extensions": {},
        }
    grouped: Dict[str, List[Dict[str, Any]]] = {coll: [] for coll, _ in COLLECTION_TO_NODE_TYPE}
    for node in business_nodes:
        coll = NODE_TYPE_TO_COLLECTION.get(node.node_type)
        if coll:
            grouped[coll].append(deepcopy(node.data_json))
    doc: Dict[str, Any] = {
        "schema_version": m.get("schema_version", SCHEMA_VERSION),
        "name": m.get("name", fallback_node.name),
        "alias_name": m.get("alias_name", []),
        "description": m.get("description", ""),
        "client": m.get("client", fallback_node.client),
        "product": m.get("product", fallback_node.product),
        "language": m.get("language", "zh-CN"),
        "definition": m.get("definition", ""),
        "object_types": grouped["object_types"],
        "relations": grouped["relations"],
        "value_sets": grouped["value_sets"],
        "rules": grouped["rules"],
        "terms": grouped["terms"],
        "examples": m.get("examples", []),
        "llm_hints": m.get("llm_hints", {}),
        "extensions": m.get("extensions", {}),
    }
    return doc


def aggregate_legacy_document(nodes: Sequence[OntologyNodeRow]) -> Optional[AggregatedLegacyRow]:
    """Aggregate active dops_ontology_node rows of one ontology_id into a dops_ontology summary row.

    Rules preserving 100% legacy compatibility while enabling per-node auditing:
    - If no non-deleted nodes exist -> None (soft-delete legacy row).
    - If manifest is active+approved (or absent) and a closed active+approved subset with >=1 object_type exists ->
      legacy row is active+approved with only that approved closure (never leaks pending/rejected nodes).
    - Otherwise -> legacy row retains full non-deleted draft with manifest's (status, audit_status).
    """
    alive = [n for n in nodes if not n.del_flag]
    if not alive:
        return None
    manifest = next((n for n in alive if n.node_type == "manifest"), None)
    business = [n for n in alive if n.node_type in BUSINESS_NODE_TYPES]
    if not business:
        return None
    manifest_allows_live = (manifest is None) or (manifest.status == "active" and manifest.audit_status == "approved")
    approved_candidates = [n for n in business if n.status == "active" and n.audit_status == "approved"]
    pruned: List[str] = []
    if manifest_allows_live and any(n.node_type == "object_type" for n in approved_candidates):
        closed_nodes, pruned = _prune_closure(approved_candidates)
        if any(n.node_type == "object_type" for n in closed_nodes):
            doc = _assemble_document(manifest, closed_nodes, alive[0])
            vd = validate_document(doc)
            return AggregatedLegacyRow(
                ontology_id=alive[0].ontology_id,
                client=vd.client,
                product=vd.product,
                app=alive[0].app,
                name=vd.name,
                alias_name=vd.alias_name,
                description=vd.description,
                data_json=vd.document,
                status="active",
                audit_status="approved",
                document_bytes=vd.document_bytes,
                pruned_node_keys=tuple(pruned),
            )
    # Full draft fallback (pending, rejected, inactive, or not yet having a closed approved object_type).
    closed_all, pruned = _prune_closure(business)
    if not any(n.node_type == "object_type" for n in closed_all):
        return None
    doc = _assemble_document(manifest, closed_all, alive[0])
    vd = validate_document(doc)
    if manifest is not None:
        row_status = manifest.status
        row_audit = manifest.audit_status
    else:
        row_status = "active" if any(n.status == "active" for n in business) else "inactive"
        row_audit = "pending"
    # If manifest was approved but no approved object_type exists yet, legacy row must not appear approved.
    if row_status == "active" and row_audit == "approved":
        row_audit = "pending"
    return AggregatedLegacyRow(
        ontology_id=alive[0].ontology_id,
        client=vd.client,
        product=vd.product,
        app=alive[0].app,
        name=vd.name,
        alias_name=vd.alias_name,
        description=vd.description,
        data_json=vd.document,
        status=row_status,
        audit_status=row_audit,
        document_bytes=vd.document_bytes,
        pruned_node_keys=tuple(pruned),
    )


def _norm_match_text(text: str) -> str:
    return _SPACE_HYPHEN_RE.sub(" ", nfkc_casefold(text)).strip()


def _dedup_aliases(raw: Sequence[Any]) -> Tuple[List[str], List[str]]:
    all_aliases: List[str] = []
    strong_aliases: List[str] = []
    seen: Set[str] = set()
    for item in raw:
        cleaned = str(item or "").strip()
        if not cleaned:
            continue
        key = _norm_match_text(cleaned)
        if not key or key in seen:
            continue
        seen.add(key)
        all_aliases.append(cleaned)
        if len(key) >= 2 and not (len(key) <= 2 and key.isascii()):
            strong_aliases.append(cleaned)
    return all_aliases, strong_aliases


def _node_aliases(node: OntologyNodeRow, norm_query: str = "") -> Tuple[List[str], List[str]]:
    """Return (all_aliases, strong_aliases); guard wide value_sets (>3 values) against cross-enum false hits."""
    base_raw: List[str] = [node.name] + list(node.alias_name or [])
    if node.node_type != "value_set":
        all_aliases, strong = _dedup_aliases(base_raw)
        return all_aliases, strong or all_aliases[:1]
    values = node.data_json.get("values", [])
    full_raw = list(base_raw)
    matched_enum_raw: List[str] = []
    for val in values:
        enum_terms = [x for x in (val.get("label"), val.get("value"), *val.get("alias_name", [])) if x]
        full_raw.extend(enum_terms)
        if norm_query and any(_alias_exact_hit(norm_query, str(t)) > 0 for t in enum_terms):
            matched_enum_raw.extend(enum_terms)
    all_aliases, all_strong = _dedup_aliases(full_raw)
    if len(values) <= 3:
        return all_aliases, all_strong or all_aliases[:1]
    if matched_enum_raw:
        _, matched_strong = _dedup_aliases(matched_enum_raw)
        if matched_strong:
            return all_aliases, matched_strong
    _, base_strong = _dedup_aliases(base_raw)
    return all_aliases, base_strong or all_aliases[:1]


def build_node_definition(node: OntologyNodeRow) -> str:
    """Build concise LLM-ready definition text from node data_json."""
    d = node.data_json
    parts: List[str] = []
    if d.get("description"):
        parts.append(str(d["description"]).strip())
    if node.node_type == "object_type":
        if d.get("definition"):
            parts.append(str(d["definition"]).strip())
        attrs = [a["name"] for a in d.get("attributes", [])[:8]]
        if attrs:
            parts.append("关键属性：" + "、".join(attrs))
    elif node.node_type == "value_set":
        vals = []
        for v in d.get("values", [])[:15]:
            lbl = v.get("label") or v.get("value")
            desc = (": " + v["description"]) if v.get("description") else ""
            vals.append("%s(%s)%s" % (lbl, v.get("value"), desc))
        if vals:
            parts.append("可选值：" + "；".join(vals))
    elif node.node_type == "rule":
        if d.get("condition") or d.get("effect"):
            parts.append("条件：%s → 结论：%s（%s）" % (d.get("condition", ""), d.get("effect", ""), d.get("severity", "")))
    elif node.node_type == "relation":
        parts.append("%s --%s--> %s（%s）" % (d.get("subject", ""), d.get("predicate", ""), d.get("object", ""), d.get("cardinality", "")))
    elif node.node_type == "term" and d.get("refers_to"):
        parts.append("指向：%s" % d["refers_to"])
    hints = d.get("llm_hints") or {}
    if isinstance(hints, dict) and hints.get("disambiguation"):
        dis = hints["disambiguation"]
        parts.append("消歧：" + ("；".join(dis) if isinstance(dis, list) else str(dis)))
    return " | ".join(p for p in parts if p)


def _tokenize(text: str) -> List[str]:
    norm = _norm_match_text(text)
    tokens = _TOKEN_RE.findall(norm)
    cjk = [t for t in tokens if len(t) == 1 and "\u4e00" <= t <= "\u9fff"]
    bigrams = [cjk[i] + cjk[i + 1] for i in range(len(cjk) - 1)]
    return tokens + bigrams


def _alias_exact_hit(norm_query: str, alias: str) -> float:
    norm_alias = _norm_match_text(alias)
    if not norm_alias:
        return 0.0
    if _SHORT_ASCII_RE.fullmatch(norm_alias):
        pattern = r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(norm_alias)
        return float(len(norm_alias)) if re.search(pattern, norm_query) else 0.0
    if norm_alias in norm_query:
        return float(len(norm_alias))
    return 0.0


def _build_linked_index(all_nodes: Sequence[OntologyNodeRow]) -> Dict[str, Any]:
    """Build O(1) lookup tables for linked relations, rules, refers_to targets, and explicit parents."""
    by_id: Dict[str, OntologyNodeRow] = {}
    by_key: Dict[str, OntologyNodeRow] = {}
    by_obj: Dict[str, List[Dict[str, str]]] = {}
    for other in all_nodes:
        by_id[other.node_id] = other
        by_key[other.node_key] = other
        if other.node_type == "rule":
            summary = {"node_id": other.node_id, "node_type": "rule", "name": other.name,
                       "summary": build_node_definition(other)}
            for target in other.data_json.get("applies_to", []):
                by_obj.setdefault(nfkc_casefold(target), []).append(summary)
        elif other.node_type == "relation":
            summary = {"node_id": other.node_id, "node_type": "relation", "name": other.name,
                       "summary": build_node_definition(other)}
            seen_ends: Set[str] = set()
            for field_name in ("subject", "object"):
                end = nfkc_casefold(other.data_json.get(field_name, ""))
                if end and end not in seen_ends:
                    seen_ends.add(end)
                    by_obj.setdefault(end, []).append(summary)
    return {"by_id": by_id, "by_key": by_key, "by_obj": by_obj}


def _linked_from_index(node: OntologyNodeRow, index: Dict[str, Any]) -> List[Dict[str, str]]:
    linked: List[Dict[str, str]] = []
    seen_ids: Set[str] = {node.node_id}

    def add_node(other: Optional[OntologyNodeRow]):
        if other is None or other.node_id in seen_ids:
            return
        seen_ids.add(other.node_id)
        linked.append({"node_id": other.node_id, "node_type": other.node_type,
                       "name": other.name, "summary": build_node_definition(other)})

    for pid in node.parent_node_ids or []:
        add_node(index["by_id"].get(pid))
    if node.node_type == "term" and node.data_json.get("refers_to"):
        head = str(node.data_json["refers_to"]).split(".", 1)[0]
        add_node(index["by_key"].get(make_node_key("object_type", head))
                 or index["by_key"].get(make_node_key("value_set", head)))
    if node.node_type == "object_type":
        for item in index["by_obj"].get(nfkc_casefold(node.name), ()):
            if item["node_id"] not in seen_ids:
                seen_ids.add(item["node_id"])
                linked.append(item)
    return linked[:10]


def _build_linked_summary(node: OntologyNodeRow, all_nodes: Sequence[OntologyNodeRow]) -> List[Dict[str, str]]:
    return _linked_from_index(node, _build_linked_index(all_nodes))


def embedding_model_id(embedder: Any) -> str:
    model = str(getattr(embedder, "model", "text-embedding-v3") or "text-embedding-v3").strip()
    dim = int(getattr(embedder, "dimension", 1024) or 1024)
    return "%s:%s" % (model, dim)


def build_node_embedding_text(node_type: str, name: str, alias_name: Sequence[str],
                              description: str, data_json: Dict[str, Any]) -> str:
    """Build concise canonical text used to embed a business ontology node."""
    stub = OntologyNodeRow(
        node_id="", ontology_id="", client="", product="", app="",
        node_type=node_type, node_key="", name=name, alias_name=list(alias_name or []),
        description=description or "", data_json=data_json or {},
        usages=[], scenes=[], content_hash="", status="active", audit_status="approved",
        revision=1, create_time="", update_time="",
    )
    aliases, _ = _node_aliases(stub)
    definition = build_node_definition(stub)
    parts = [p for p in (" / ".join(aliases), definition) if p]
    return " | ".join(parts)[:2000]


def normalize_embedding_vector(vector: Any) -> Optional[np.ndarray]:
    if vector is None:
        return None
    arr = np.asarray(vector, dtype=np.float32).reshape(-1)
    if arr.size == 0 or not np.all(np.isfinite(arr)):
        return None
    norm = float(np.linalg.norm(arr))
    if norm <= 0.0:
        return None
    return (arr / norm).astype(np.float32, copy=False)


def normalize_and_pack_embedding(vector: Any) -> Optional[bytes]:
    unit = normalize_embedding_vector(vector)
    return unit.tobytes() if unit is not None else None


def unpack_embedding(blob: Optional[bytes], expected_dim: Optional[int] = None) -> Optional[np.ndarray]:
    if not blob:
        return None
    raw = bytes(blob) if isinstance(blob, (bytearray, memoryview)) else blob
    if not isinstance(raw, bytes) or len(raw) == 0 or len(raw) % 4 != 0:
        return None
    arr = np.frombuffer(raw, dtype=np.float32)
    if expected_dim is not None and arr.size != expected_dim:
        return None
    return arr


def compute_vector_scores(
    query_vec: np.ndarray,
    candidates: Sequence[OntologyNodeRow],
    all_scope_nodes: Optional[Sequence[OntologyNodeRow]] = None,
    bundle_version: Optional[str] = None,
    model_id: Optional[str] = None,
    cache: Optional[OrderedDict] = None,
    cache_max_entries: int = 32,
) -> Dict[str, float]:
    """Compute cosine similarity against persisted unit float32 node embeddings with optional bundle_version cache."""
    if query_vec is None or query_vec.size == 0 or not candidates:
        return {}
    dim = int(query_vec.size)
    cache_key = (bundle_version, model_id or "", dim) if bundle_version else None
    entry = None
    if cache is not None and cache_key is not None and cache_key in cache:
        cache.move_to_end(cache_key)
        entry = cache[cache_key]
    if entry is None:
        source_nodes = all_scope_nodes if all_scope_nodes is not None else candidates
        node_ids: List[str] = []
        vecs: List[np.ndarray] = []
        for node in source_nodes:
            if model_id and node.embedding_model and node.embedding_model != model_id:
                continue
            arr = unpack_embedding(node.embedding, expected_dim=dim)
            if arr is not None:
                node_ids.append(node.node_id)
                vecs.append(arr)
        matrix = np.vstack(vecs) if vecs else None
        index_map = {nid: idx for idx, nid in enumerate(node_ids)}
        entry = (node_ids, index_map, matrix)
        if cache is not None and cache_key is not None:
            cache[cache_key] = entry
            while len(cache) > cache_max_entries:
                cache.popitem(last=False)
    _, index_map, matrix = entry
    if matrix is None:
        return {}
    cand_ids = [n.node_id for n in candidates if n.node_id in index_map]
    if not cand_ids:
        return {}
    rows = [index_map[nid] for nid in cand_ids]
    scores = matrix[rows] @ query_vec
    return {nid: float(score) for nid, score in zip(cand_ids, scores)}


def rank_nodes_for_query(
    candidates: Sequence[OntologyNodeRow],
    query: str = "",
    top_k: int = 40,
    include_linked: bool = True,
    all_scope_nodes: Optional[Sequence[OntologyNodeRow]] = None,
    vector_scores: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    """Hybrid recall/ranking over ontology nodes: exact alias pin + BM25 lexical + optional vector RRF."""
    pool = list(candidates)
    if not pool:
        return []
    scope_all = list(all_scope_nodes) if all_scope_nodes is not None else pool
    norm_q = _norm_match_text(query)
    if not norm_q:
        selected = [(node, 1.0, "all") for node in pool[:top_k]]
    else:
        q_tokens = _tokenize(norm_q)
        q_set = set(q_tokens)
        doc_tokens: List[List[str]] = []
        df: Dict[str, int] = {}
        exact_hits: List[Tuple[int, float]] = []
        for idx, node in enumerate(pool):
            aliases, _ = _node_aliases(node)
            best_exact = max((_alias_exact_hit(norm_q, a) for a in aliases), default=0.0)
            if best_exact > 0:
                exact_hits.append((idx, best_exact))
            text = " ".join(aliases) + " " + build_node_definition(node)
            toks = _tokenize(text)
            doc_tokens.append(toks)
            for tok in set(toks):
                df[tok] = df.get(tok, 0) + 1
        n_docs = len(pool)
        avg_dl = sum(len(t) for t in doc_tokens) / max(1, n_docs)
        bm25_scores: List[Tuple[int, float]] = []
        for idx, toks in enumerate(doc_tokens):
            if not toks or not q_set:
                bm25_scores.append((idx, 0.0))
                continue
            tf: Dict[str, int] = {}
            for tok in toks:
                if tok in q_set:
                    tf[tok] = tf.get(tok, 0) + 1
            dl = len(toks)
            score = 0.0
            for tok, freq in tf.items():
                idf = math.log(1.0 + (n_docs - df.get(tok, 0) + 0.5) / (df.get(tok, 0) + 0.5))
                score += idf * (freq * 2.2) / (freq + 1.2 * (1.0 - 0.75 + 0.75 * dl / max(1.0, avg_dl)))
            bm25_scores.append((idx, score))

        # Tier 1: exact alias matches pinned first (longest match first), up to half of top_k.
        exact_hits.sort(key=lambda item: (-item[1], item[0]))
        exact_rank = {idx: rank for rank, (idx, _) in enumerate(exact_hits, 1)}
        bm25_ranked = [idx for idx, s in sorted(bm25_scores, key=lambda x: (-x[1], x[0])) if s > 0]
        bm25_rank = {idx: rank for rank, idx in enumerate(bm25_ranked, 1)}
        vec_rank: Dict[int, int] = {}
        if vector_scores:
            vec_ranked = sorted(range(n_docs), key=lambda i: (-vector_scores.get(pool[i].node_id, -1.0), i))
            vec_rank = {idx: rank for rank, idx in enumerate(vec_ranked, 1)}

        fused: List[Tuple[int, float, str]] = []
        for idx in range(n_docs):
            e_r = exact_rank.get(idx)
            b_r = bm25_rank.get(idx)
            v_r = vec_rank.get(idx)
            if e_r is None and b_r is None and v_r is None:
                continue
            rrf = (1.0 / (60.0 + b_r) if b_r else 0.0) + (1.0 / (60.0 + v_r) if v_r else 0.0)
            if e_r is not None:
                score = 10.0 + 1.0 / (10.0 + e_r) + rrf
                source = "exact_alias"
            elif b_r is not None and v_r is not None:
                score = rrf
                source = "hybrid"
            elif b_r is not None:
                score = rrf
                source = "lexical"
            else:
                score = rrf
                source = "vector"
            fused.append((idx, score, source))
        fused.sort(key=lambda item: (-item[1], item[0]))
        selected = [(pool[idx], round(score, 6), source) for idx, score, source in fused[:top_k]]

    linked_index = _build_linked_index(scope_all) if include_linked else None
    results: List[Dict[str, Any]] = []
    for node, score, match_source in selected:
        aliases, strong_aliases = _node_aliases(node, norm_query=norm_q)
        item: Dict[str, Any] = {
            "node_id": node.node_id,
            "ontology_id": node.ontology_id,
            "node_type": node.node_type,
            "node_key": node.node_key,
            "name": node.name,
            "aliases": aliases,
            "strong_aliases": strong_aliases,
            "description": node.description,
            "definition": build_node_definition(node),
            "usages": list(node.usages),
            "retrievable": "retrieval" in node.usages,
            "scenes": list(node.scenes),
            "parent_node_ids": list(node.parent_node_ids or []),
            "hierarchy_level": int(node.hierarchy_level),
            "revision": int(node.revision),
            "content_hash": node.content_hash,
            "score": score,
            "match_source": match_source,
        }
        if linked_index is not None:
            item["linked"] = _linked_from_index(node, linked_index)
        results.append(item)
    return results
