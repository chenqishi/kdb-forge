from copy import deepcopy
from unittest.mock import Mock

import pytest

from kdb.retrieval.ontology.errors import OntologyError
from kdb.retrieval.ontology.service import OntologyService, describe_scope


def test_create_projection_status_and_conflict(doc, repo, service):
    doc.update(client="wayfair", product="ecommerce")
    created = service.insert_ontology({"data_json": doc})["ontology"]
    assert created["revision"] == 1
    assert created["client"] == "wayfair"
    assert "data_json" not in created
    assert service.get_ontology(created["ontology_id"], audit_status="pending")["ontology"]["data_json"]["client"] == "wayfair"
    assert sum(call[0] == "insert" for call in repo.calls) == 1
    with pytest.raises(OntologyError) as caught:
        service.insert_ontology({"data_json": doc, "status": "inactive"})
    assert caught.value.code == "ONTOLOGY_NAME_CONFLICT"
    assert caught.value.details[0]["existing_ontology_id"] == created["ontology_id"]


def test_invalid_status_never_calls_repository(doc):
    repo = Mock()
    with pytest.raises(OntologyError) as caught:
        OntologyService(repo).insert_ontology({"data_json": doc, "status": "invalid"})
    assert caught.value.http_status == 400
    assert repo.mock_calls == []


def test_replace_scope_conflict_and_not_found_order(doc, repo, service):
    oid = service.insert_ontology({"data_json": doc})["ontology"]["ontology_id"]
    doc["client"] = "changed"
    with pytest.raises(OntologyError) as caught:
        service.update_ontology(oid, {"data_json": doc, "revision": 1})
    assert caught.value.code == "ONTOLOGY_SCOPE_IMMUTABLE"
    assert not any(call[0] == "replace" for call in repo.calls)
    repo.calls.clear()
    with pytest.raises(OntologyError) as caught:
        service.update_ontology("0" * 32, {"data_json": None, "revision": 1})
    assert caught.value.http_status == 404
    assert repo.calls == [("get", "0" * 32)]


def test_replace_stale_revision_and_deleted_cannot_be_replaced(doc, repo, service):
    oid = service.insert_ontology({"data_json": doc})["ontology"]["ontology_id"]
    repo.rows[oid].revision = 5
    with pytest.raises(OntologyError) as caught:
        service.update_ontology(oid, {"data_json": doc, "revision": 1})
    assert caught.value.details == [{"current_revision": 5}]
    assert caught.value.code == "ONTOLOGY_REVISION_CONFLICT"
    service.delete_ontology(oid)
    with pytest.raises(OntologyError) as caught:
        service.update_ontology_status(oid, {"status": "active", "revision": 6})
    assert caught.value.http_status == 404


def test_delete_idempotence_recreation_and_missing(doc, service):
    for _ in range(3):
        oid = service.insert_ontology({"data_json": doc})["ontology"]["ontology_id"]
        first = service.delete_ontology(oid, 1)
        second = service.delete_ontology(oid, 1)
        assert first["ontology"]["revision"] == second["ontology"]["revision"] == 2
        assert second["message"] == "本体已删除"
        assert second["ontology"]["del_flag"] == 1
        assert service.get_ontology(oid, include_deleted=True, audit_status="all")["ontology"]["del_flag"] == 1
    with pytest.raises(OntologyError) as caught:
        service.delete_ontology("0" * 32)
    assert caught.value.http_status == 404


@pytest.mark.parametrize("client,product,app,requested,scope,fallback", [
    ("wayfair", "ecommerce", "2091769930437988353", ("wayfair", "ecommerce", "2091769930437988353"), "app_client_product", False),
    ("wayfair", "", "2091769930437988353", ("wayfair", "ecommerce", "2091769930437988353"), "app_client", True),
    ("wayfair", "ecommerce", "", ("wayfair", "ecommerce", "2091769930437988353"), "client_product", True),
    ("wayfair", "", "2091769930437988353", ("wayfair", "", "2091769930437988353"), "app_client", False),
    ("wayfair", "ecommerce", "2091769930437988353", ("wayfair", "", "2091769930437988353"), "app_client_product", True),
    ("wayfair", "ecommerce", "", ("wayfair", "ecommerce", ""), "client_product", False),
    ("wayfair", "", "", ("wayfair", "ecommerce", ""), "client", True),
    ("", "ecommerce", "", ("wayfair", "ecommerce", ""), "industry", True),
    ("", "", "", ("wayfair", "ecommerce", ""), "global", True),
    ("wayfair", "", "", ("wayfair", "", ""), "client", False),
    ("wayfair", "ecommerce", "", ("wayfair", "", ""), "client_product", True),
])
def test_scope_is_based_on_selected_row(client, product, app, requested, scope, fallback):
    assert describe_scope(Mock(client=client, product=product, app=app), *requested) == (scope, fallback)
    assert describe_scope(None, *requested) == ("none", True)


def test_resolve_never_merges_and_inactive_falls_back(doc, service):
    industry = deepcopy(doc)
    industry.update(product="ecommerce", name="行业模板")
    industry["object_types"].append({"name": "行业专属", "identity": ["id"], "attributes": [{"name": "id", "data_type": "string"}]})
    service.insert_ontology({"data_json": industry, "audit_status": "approved"})
    doc.update(client="wayfair", product="ecommerce")
    oid = service.insert_ontology({"data_json": doc, "status": "inactive", "audit_status": "approved"})["ontology"]["ontology_id"]
    assert service.select_ontology("wayfair", "ecommerce")["scope"] == "industry"
    service.update_ontology_status(oid, {"status": "active", "revision": 1})
    chosen = service.select_ontology("wayfair", "ecommerce")["ontology"]["data_json"]
    assert len(chosen["object_types"]) == 1
    assert "outline" in service.select_ontology("wayfair", "ecommerce", include_document=False)["ontology"]
    service.delete_ontology(oid)
    assert service.select_ontology("wayfair", "ecommerce")["scope"] == "industry"


def test_list_preserves_absent_vs_empty_scope(doc, repo, service):
    service.insert_ontology({"data_json": doc, "audit_status": "approved"})
    result = service.list_ontologies(client="", status="active", page=2, page_size=5)
    filters = repo.calls[-1][1]
    assert filters["client"] == "" and filters["product"] is None
    assert filters["offset"] == 5
    assert result["total"] == 1 and result["items"] == []


@pytest.mark.parametrize("page,size", [(0, 100), (1, 0), (1, 101), (True, 10), (1, "10"), (1.5, 10)])
def test_pagination_rejected_before_repository(service, repo, page, size):
    with pytest.raises(OntologyError) as caught:
        service.list_ontologies(page=page, page_size=size)
    assert caught.value.http_status == 400
    assert caught.value.message == "请求参数不合法"
    assert repo.calls == []


@pytest.mark.parametrize("audit_status", ["pending", "rejected"])
def test_unreviewed_customer_falls_back_and_replacement_requires_review(doc, service, audit_status):
    industry = service.insert_ontology({"data_json": dict(doc, product="retail"), "audit_status": "approved"})["ontology"]
    customer_doc = dict(doc, client="customer", product="retail")
    customer = service.insert_ontology({"data_json": customer_doc, "audit_status": audit_status})["ontology"]
    assert service.select_ontology("customer", "retail")["ontology"]["ontology_id"] == industry["ontology_id"]
    oid = customer["ontology_id"]
    service.update_ontology(oid, {"revision": 1, "audit_status": "approved"})
    assert service.select_ontology("customer", "retail")["ontology"]["ontology_id"] == oid
    updated = service.update_ontology(oid, {"revision": 2, "data_json": dict(customer_doc, description="changed")})["ontology"]
    assert (updated["status"], updated["audit_status"]) == ("active", "pending")
    assert service.select_ontology("customer", "retail")["ontology"]["ontology_id"] == industry["ontology_id"]
    approved = service.update_ontology(oid, {"revision": 3, "data_json": customer_doc,
                                             "audit_status": "approved"})["ontology"]
    assert approved["audit_status"] == "approved" and approved["revision"] == 4
    assert service.select_ontology("customer", "retail")["ontology"]["ontology_id"] == oid


def test_invalid_audit_status_does_not_write(doc):
    repo = Mock()
    with pytest.raises(OntologyError) as caught:
        OntologyService(repo).insert_ontology({"data_json": doc, "audit_status": "all"})
    assert caught.value.http_status == 400
    assert repo.mock_calls == []


def test_partial_update_model_and_dict_preserve_document(doc, service, repo):
    from kdb.entrypoints.http.retrieval.ontology_models import UpdateOntologyRequest
    oid = service.insert_ontology({"data_json": doc})["ontology"]["ontology_id"]
    original = deepcopy(repo.rows[oid].data_json)
    body = UpdateOntologyRequest(ontology_id=oid, revision=1, audit_status="approved")
    result = service.update_ontology(oid, body)["ontology"]
    assert result["audit_status"] == "approved" and result["revision"] == 2
    assert not any(call[0] == "replace" for call in repo.calls)
    assert repo.rows[oid].data_json == original
    service.update_ontology(oid, {"revision": 2, "status": "inactive"})
    assert repo.rows[oid].audit_status == "approved" and repo.rows[oid].data_json == original
    service.delete_ontology(oid)
    with pytest.raises(OntologyError) as caught:
        service.update_ontology(oid, {"revision": 4, "audit_status": "rejected"})
    assert caught.value.http_status == 404


def test_app_level_crud_isolation_and_scheme_a_guards(doc, service):
    client_doc = dict(doc, client="wayfair", product="ecommerce")
    base = service.insert_ontology({"data_json": client_doc, "audit_status": "approved"})["ontology"]
    app1 = service.insert_ontology({"data_json": client_doc, "app": "2091769930437988353", "audit_status": "approved"})["ontology"]
    app2 = service.insert_ontology({"data_json": client_doc, "app": "app_2", "audit_status": "approved"})["ontology"]
    assert base["app"] == "" and app1["app"] == "2091769930437988353" and app2["app"] == "app_2"
    # Same (client, product, app, name) still conflicts.
    with pytest.raises(OntologyError) as caught:
        service.insert_ontology({"data_json": client_doc, "app": "2091769930437988353"})
    assert caught.value.code == "ONTOLOGY_NAME_CONFLICT"
    # List default returns app='' only; specific app returns that app; app=all returns all.
    assert [i["ontology_id"] for i in service.list_ontologies(client="wayfair")["items"]] == [base["ontology_id"]]
    assert [i["ontology_id"] for i in service.list_ontologies(app="2091769930437988353")["items"]] == [app1["ontology_id"]]
    assert len(service.list_ontologies(client="wayfair", app="all")["items"]) == 3
    # Scheme A get: omitted app works; matching app works; wrong app returns 404.
    assert service.get_ontology(app1["ontology_id"])["ontology"]["app"] == "2091769930437988353"
    assert service.get_ontology(app1["ontology_id"], app="2091769930437988353")["ontology"]["ontology_id"] == app1["ontology_id"]
    assert service.get_ontology(app1["ontology_id"], view="document")["app"] == "2091769930437988353"
    for wrong in ("", "app_2"):
        with pytest.raises(OntologyError) as caught:
            service.get_ontology(app1["ontology_id"], app=wrong)
        assert caught.value.http_status == 404
    # Scheme A update/update_status: omitted app preserves app; same app works; changed app returns 409.
    updated = service.update_ontology(app1["ontology_id"], {"revision": 1, "data_json": dict(client_doc, description="v2"), "audit_status": "approved"})["ontology"]
    assert updated["app"] == "2091769930437988353" and updated["revision"] == 2
    status_ok = service.update_ontology_status(app1["ontology_id"], {"revision": 2, "status": "inactive", "app": "2091769930437988353"})["ontology"]
    assert status_ok["revision"] == 3 and status_ok["app"] == "2091769930437988353"
    for payload in ({"revision": 3, "app": "app_2"}, {"revision": 3, "app": "", "status": "active"},
                    {"revision": 3, "app": "app_2", "data_json": client_doc}):
        with pytest.raises(OntologyError) as caught:
            service.update_ontology(app1["ontology_id"], payload)
        assert caught.value.code == "ONTOLOGY_SCOPE_IMMUTABLE"
    with pytest.raises(OntologyError) as caught:
        service.update_ontology_status(app1["ontology_id"], {"revision": 3, "status": "active", "app": "app_2"})
    assert caught.value.code == "ONTOLOGY_SCOPE_IMMUTABLE"
    with pytest.raises(OntologyError) as caught:
        service.update_ontology(app1["ontology_id"], {"revision": 3, "app": "2091769930437988353"})
    assert caught.value.http_status == 400
    # Scheme A delete: wrong app returns 404 without deleting; omitted or matching deletes; wrong app on deleted still 404.
    with pytest.raises(OntologyError) as caught:
        service.delete_ontology(app1["ontology_id"], 3, app="app_2")
    assert caught.value.http_status == 404
    assert service.get_ontology(app1["ontology_id"])["ontology"]["del_flag"] == 0
    deleted = service.delete_ontology(app1["ontology_id"], 3, app="2091769930437988353")
    assert deleted["deleted"] is True and deleted["ontology"]["app"] == "2091769930437988353"
    with pytest.raises(OntologyError) as caught:
        service.delete_ontology(app1["ontology_id"], app="app_2")
    assert caught.value.http_status == 404
    assert service.delete_ontology(app2["ontology_id"])["deleted"] is True


def test_app_six_layer_select_fallback_and_validation_errors(doc, service):
    g = service.insert_ontology({"data_json": dict(doc, name="global"), "audit_status": "approved"})["ontology"]
    ind = service.insert_ontology({"data_json": dict(doc, product="ecommerce", name="ind"), "audit_status": "approved"})["ontology"]
    cli = service.insert_ontology({"data_json": dict(doc, client="wayfair", name="cli"), "audit_status": "approved"})["ontology"]
    cp = service.insert_ontology({"data_json": dict(doc, client="wayfair", product="ecommerce", name="cp"), "audit_status": "approved"})["ontology"]
    ac = service.insert_ontology({"data_json": dict(doc, client="wayfair", name="ac"), "app": "app1", "audit_status": "approved"})["ontology"]
    acp = service.insert_ontology({"data_json": dict(doc, client="wayfair", product="ecommerce", name="acp"), "app": "app1", "audit_status": "approved"})["ontology"]
    # Other app row must never participate in app1 or client-only select.
    service.insert_ontology({"data_json": dict(doc, client="wayfair", product="ecommerce", name="other"), "app": "app2", "audit_status": "approved"})

    # Omitted app ignores all app rows.
    r0 = service.select_ontology("wayfair", "ecommerce")
    assert (r0["scope"], r0["fallback"], r0["ontology"]["ontology_id"], r0["request"]["app"]) == ("client_product", False, cp["ontology_id"], "")

    # 6-layer cascade for app1.
    expected = [
        ("app_client_product", False, acp["ontology_id"]),
        ("app_client", True, ac["ontology_id"]),
        ("client_product", True, cp["ontology_id"]),
        ("client", True, cli["ontology_id"]),
        ("industry", True, ind["ontology_id"]),
        ("global", True, g["ontology_id"]),
    ]
    for scope, fallback, oid in expected:
        res = service.select_ontology("wayfair", "ecommerce", app="app1")
        assert (res["scope"], res["fallback"], res["ontology"]["ontology_id"], res["request"]["app"]) == (scope, fallback, oid, "app1")
        service.delete_ontology(oid)
    assert service.select_ontology("wayfair", "ecommerce", app="app1")["scope"] == "none"

    # Validation: app without client, or app='all' outside list.
    for fn in (
        lambda: service.insert_ontology({"data_json": doc, "app": "app1"}),
        lambda: service.insert_ontology({"data_json": dict(doc, client="wayfair"), "app": "all"}),
        lambda: service.select_ontology("", "ecommerce", app="app1"),
        lambda: service.select_ontology("wayfair", "ecommerce", app="all"),
        lambda: service.list_ontologies(client="", app="app1"),
        lambda: service.get_ontology(g["ontology_id"], app="all"),
        lambda: service.delete_ontology(g["ontology_id"], app="all"),
        lambda: service.update_ontology(g["ontology_id"], {"revision": 1, "status": "inactive", "app": "all"}),
    ):
        with pytest.raises(OntologyError) as caught:
            fn()
        assert caught.value.http_status == 400
