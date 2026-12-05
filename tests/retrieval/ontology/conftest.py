from copy import deepcopy
from datetime import datetime
from uuid import uuid4

import pytest

from kdb.retrieval.ontology.errors import OntologyError, ONTOLOGY_NAME_CONFLICT
from kdb.retrieval.ontology.repository import OntologyRow
from kdb.retrieval.ontology.service import OntologyService


@pytest.fixture
def doc():
    return {"schema_version": "1.0", "name": "最小示例", "object_types": [
        {"name": "消息", "identity": ["消息ID"], "attributes": [{"name": "消息ID", "data_type": "string"}]}]}


class MemoryRepository:
    """A service/HTTP test boundary, never a production persistence fallback."""
    def __init__(self):
        self.rows = {}
        self.calls = []

    def _conflict(self, vd, app="", exclude=None):
        for row in self.rows.values():
            if not row.del_flag and row.ontology_id != exclude and (row.client, row.product, row.app, row.name) == (vd.client, vd.product, app, vd.name):
                raise OntologyError(ONTOLOGY_NAME_CONFLICT, 409, "duplicate", [{"existing_ontology_id": row.ontology_id,
                                    "status": row.status, "audit_status": row.audit_status, "revision": row.revision}])

    def insert_ontology(self, vd, status, audit_status, app=""):
        self.calls.append(("insert", vd, status, audit_status, app))
        self._conflict(vd, app)
        oid = uuid4().hex
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        self.rows[oid] = OntologyRow(oid, vd.client, vd.product, app, vd.name, vd.alias_name, vd.description,
                                     status, audit_status, 1, now, now, 0, deepcopy(vd.document))
        return oid

    def select_ontology_by_id(self, oid):
        self.calls.append(("get", oid))
        return deepcopy(self.rows.get(oid))

    def update_ontology_document(self, oid, revision, vd, status, audit_status, app=""):
        self.calls.append(("replace", oid, app))
        self._conflict(vd, app, oid)
        row = self.rows.get(oid)
        if row is None or row.del_flag or row.revision != revision:
            return 0
        row.name, row.alias_name, row.description = vd.name, vd.alias_name, vd.description
        row.data_json = deepcopy(vd.document)
        row.status = status
        row.audit_status = audit_status
        row.revision += 1
        return 1

    def update_ontology_status(self, oid, revision, status=None, audit_status=None):
        row = self.rows.get(oid)
        if row is None or row.del_flag or row.revision != revision:
            return 0
        if status is not None:
            row.status = status
        if audit_status is not None:
            row.audit_status = audit_status
        row.revision += 1
        return 1

    def delete_ontology(self, oid, revision, app=None):
        row = self.rows.get(oid)
        if row is None or row.del_flag or (app is not None and row.app != app) or (revision is not None and row.revision != revision):
            return 0
        row.del_flag = 1
        row.revision += 1
        return 1

    def select_ontology(self, client, product, name, app=""):
        self.calls.append(("resolve", client, product, name, app))
        rows = [r for r in self.rows.values() if not r.del_flag and r.status == "active" and r.audit_status == "approved"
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
        self.calls.append(("list", filters))
        rows = [r for r in self.rows.values() if (filters["include_deleted"] or not r.del_flag)
                and all(filters.get(key) is None or getattr(r, key) == filters.get(key)
                        for key in ("client", "product", "app", "status", "audit_status"))]
        start = filters["offset"]
        return deepcopy(rows[start:start + filters["limit"]]), len(rows)


@pytest.fixture
def repo():
    return MemoryRepository()


@pytest.fixture
def service(repo):
    return OntologyService(repo)
