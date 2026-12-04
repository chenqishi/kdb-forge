from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from kdb.entrypoints.http.retrieval.app import app
from kdb.retrieval.application import runtime
from kdb.retrieval.application.search_index_data_interface import SearchDataInterface
from kdb.retrieval.search.queries import search_data_by_query
from tests.retrieval.test_es8_interface import routed_clients


@pytest.mark.parametrize("conditions", [
    {},
    {"condition_dicts": [{"platform": "web"}, {"data_type": "qa", "audit_result": 2}]},
])
def test_search_exclusions_reach_both_recall_routes(routed_clients, monkeypatch, conditions):
    engine, clients = routed_clients
    interface = SearchDataInterface.__new__(SearchDataInterface)
    interface.engine = engine
    interface.embedding_tools = Mock()
    interface.embedding_tools.text2embedding.return_value = [1, 0, 0]
    monkeypatch.setattr(runtime, "SEARCH_DATA_INTERFACE", interface)
    http = TestClient(app)

    def recall_filters(**extra):
        response = http.post("/search", json={"text": "refund", **conditions, **extra})
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["results"]] == ["qa_default"]
        batch = next(args for name, args in reversed(clients["serverless"].calls) if name == "msearch")
        text_query, vector_query = [body["query"]["bool"] for body in batch["searches"][1::2]]
        shared_filter, = text_query["must"]
        assert vector_query["must"] == [shared_filter]
        assert vector_query["should"][0]["nested"]["query"]["knn"]["filter"] == shared_filter
        return shared_filter["bool"]

    original = recall_filters()
    for empty in (None, [], [{}]):
        assert recall_filters(exclude_condition_dicts=empty) == original

    filters = recall_filters(exclude_condition_dicts=[
        {"category_ids": ["C1", "C2"]},
        {"from_type": "document", "from_file_name": "old.pdf"},
        {"_id": ["old-id"], "del_flag": 0},
        {},
    ])
    assert {"term": {"del_flag": 0}} in original["must"]
    assert filters["must"] == original["must"]
    assert filters["must_not"] == [{"bool": {"minimum_should_match": 1, "should": [
        {"bool": {"must": [{"terms": {"primary_category.category_ids": ["C1", "C2"]}}]}},
        {"bool": {"must": [{"term": {"from_type": "document"}},
                           {"term": {"ext_info.from_file_name.keyword": "old.pdf"}}]}},
        {"bool": {"must": [{"ids": {"values": ["old-id"]}}, {"term": {"del_flag": 0}}]}},
    ]}}]


def test_reused_condition_group_only_gets_audit_defaults_on_positive_side():
    group = {"from_type": "document"}
    interface = Mock()
    interface.engine.search_multi.return_value = ([], 0)
    search_data_by_query(interface, "refund", condition_dicts=[group], exclude_condition_dicts=[group])
    query = interface.engine.search_multi.call_args.args[0]
    assert query["attribute"] == [{"from_type": "document", "audit_result": [1, 2, -1]}]
    assert query["exclude_condition_dicts"] == [{"from_type": "document"}]
