import kdb.retrieval.application.runtime as retrieval_runtime
import kdb.entrypoints.http.retrieval.bootstrap as _http_retrieval_bootstrap
import kdb.retrieval.application.runtime as _retrieval_application_runtime
"""Current public service and lifecycle contracts under replaced I/O boundaries."""
import asyncio
import importlib
from types import SimpleNamespace
from unittest.mock import Mock


def test_public_application_export_keeps_category_behavior():
    package = importlib.import_module("kdb")
    canonical = importlib.import_module("kdb.retrieval.application.search_index_data_interface")
    assert package.SearchDataInterface is canonical.SearchDataInterface
    assert hasattr(canonical.SearchDataInterface, "infer_payoneer_olive_category")


def test_retrieval_keeps_all_twelve_post_routes():
    service = importlib.import_module("kdb.entrypoints.http.retrieval.app")
    expected = {
        "/search", "/web_search", "/get_from_type_count", "/insert", "/delete",
        "/get_value_collection", "/list_file_names", "/preview_delete_by_file",
        "/delete_by_file", "/update_by_condition", "/modify_knowledge_direct_update",
        "/modify_knowledge",
    }
    actual = {route.path for route in service.app.routes if "POST" in getattr(route, "methods", ())}
    assert actual == expected | {
        "/knowledge_similarity_cleanup",
        "/insert_ontology", "/get_ontology", "/list_ontologies",
        "/update_ontology", "/update_ontology_status", "/delete_ontology", "/select_ontology",
        "/list_ontology_nodes", "/get_ontology_node", "/upsert_ontology_node",
        "/audit_ontology_nodes", "/delete_ontology_node", "/search_ontology_nodes",
    }


def test_service_lifespan_constructs_both_real_factory_roles(monkeypatch):
    module = importlib.import_module("kdb.entrypoints.http.retrieval.app")
    interface = SimpleNamespace(engine=Mock())
    modifier = object()
    initialize = Mock(return_value=interface)
    modify_factory = Mock(return_value=modifier)
    monkeypatch.setattr(retrieval_runtime, "SEARCH_DATA_INTERFACE", None)
    monkeypatch.setattr(retrieval_runtime, "MODIFY_KNOWLEDGE_HANDLE", None)
    monkeypatch.setattr(_http_retrieval_bootstrap, "init_config", initialize)
    monkeypatch.setattr(_http_retrieval_bootstrap, "ModifyKnowledge", modify_factory)
    monkeypatch.setattr(module.sys, "argv", ["kdb.entrypoints.http.retrieval.app", "isolated-test-config.json"])

    async def run():
        async with _http_retrieval_bootstrap.lifespan(module.app):
            assert retrieval_runtime.SEARCH_DATA_INTERFACE is interface
            assert retrieval_runtime.MODIFY_KNOWLEDGE_HANDLE is modifier

    asyncio.run(run())
    initialize.assert_called_once_with("isolated-test-config.json")
    modify_factory.assert_called_once_with(interface)
