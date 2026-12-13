from unittest.mock import Mock

from fastapi.testclient import TestClient

from kdb.entrypoints.http.retrieval.app import app
from kdb.retrieval.application import runtime
from kdb.retrieval.application.search_index_data_interface import SearchDataInterface
from kdb.retrieval.search.queries import search_data_by_query
from tests.retrieval.test_es8_interface import routed_clients


def test_ontology_constraint_phrase_filter_and_zero_diff_default(routed_clients, monkeypatch):
    engine, clients = routed_clients
    interface = SearchDataInterface.__new__(SearchDataInterface)
    interface.engine = engine
    interface.embedding_tools = Mock()
    interface.embedding_tools.text2embedding.return_value = [1, 0, 0]
    monkeypatch.setattr(runtime, "SEARCH_DATA_INTERFACE", interface)
    http = TestClient(app)

    def recall_filters(**extra):
        response = http.post("/search", json={"text": "入仓怎么收费", **extra})
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["results"]] == ["qa_default"]
        batch = next(args for name, args in reversed(clients["serverless"].calls) if name == "msearch")
        text_query, vector_query = [body["query"]["bool"] for body in batch["searches"][1::2]]
        shared_filter, = text_query["must"]
        assert vector_query["must"] == [shared_filter]
        assert vector_query["should"][0]["nested"]["query"]["knn"]["filter"] == shared_filter
        return shared_filter["bool"]

    # 1. Omitted or explicit null ontology_constraint -> exact byte-identical DSL.
    original = recall_filters()
    assert recall_filters(ontology_constraint=None) == original

    # 2. phrase_filter caps terms at 6, deduplicates, uses multi_match(phrase, slop=0), and composes with exclusions.
    constrained = recall_filters(
        exclude_condition_dicts=[{"_id": ["already-seen-1", "already-seen-2"]}],
        ontology_constraint={
            "node_id": "a" * 32,
            "name": "Non-WC Hub",
            "terms": [
                "Non-WC Hub", "Non-West Coast Hub", "非西海岸枢纽",
                "non-wc hub", "  ", "Term4", "Term5", "Term6", "Term7-Truncated",
            ],
            "mode": "phrase_filter",
            "fields": ["title", "synonyms_title", "content"],
            "min_hits_fallback": 1,
        },
    )
    assert constrained["must"][:-1] == original["must"]
    phrase_clause = constrained["must"][-1]
    assert phrase_clause == {
        "bool": {
            "minimum_should_match": 1,
            "should": [
                {"multi_match": {"query": term, "fields": ["title", "synonyms_title", "content"], "type": "phrase", "slop": 0}}
                for term in ["Non-WC Hub", "Non-West Coast Hub", "非西海岸枢纽", "Term4", "Term5", "Term6"]
            ],
        }
    }
    assert constrained["must_not"] == [
        {"bool": {"minimum_should_match": 1, "should": [
            {"bool": {"must": [{"ids": {"values": ["already-seen-1", "already-seen-2"]}}]}}
        ]}}
    ]

    # 3. Empty terms falls back to [name]; custom parent fields subset is respected.
    name_only = recall_filters(
        ontology_constraint={
            "name": "CastleGate",
            "terms": ["  "],
            "fields": ["title", "content"],
        },
    )
    assert name_only["must"][-1] == {
        "bool": {
            "minimum_should_match": 1,
            "should": [
                {"multi_match": {"query": "CastleGate", "fields": ["title", "content"], "type": "phrase", "slop": 0}}
            ],
        }
    }

    # 4. Invalid parent field or empty name is rejected with 422.
    bad_field = http.post("/search", json={
        "text": "test",
        "ontology_constraint": {"name": "SPO", "fields": ["indexes.text"]},
    })
    assert bad_field.status_code == 422
    bad_name = http.post("/search", json={
        "text": "test",
        "ontology_constraint": {"name": ""},
    })
    assert bad_name.status_code == 422


def test_ontology_constraint_min_hits_fallback_and_disable():
    # Primary phrase_filter returns 0 hits -> triggers anchored fallback without ontology_constraint,
    # preserving condition_dicts and exclude_condition_dicts.
    interface = Mock()
    interface.embedding_tools.text2embedding.side_effect = [[1.0, 0.0], [0.0, 1.0]]
    interface._cal_similarity.return_value = 0.88
    fallback_doc = {"_id": "doc_fb", "title": "Non-WC Hub 费用", "content": "说明"}
    interface.engine.search_multi.side_effect = [([], 0), ([fallback_doc], 1)]

    docs, total = search_data_by_query(
        interface,
        query="入仓怎么收费",
        index_names="wayfair",
        condition_dicts=[{"data_type": ["qa"]}],
        exclude_condition_dicts=[{"_id": ["seen_1"]}],
        ontology_constraint={
            "node_id": "b" * 32,
            "name": "Non-WC Hub",
            "terms": ["Non-WC Hub", "Non-West Coast Hub", "非西海岸枢纽", "第四别名"],
            "mode": "phrase_filter",
            "fields": ["title", "synonyms_title", "content"],
            "min_hits_fallback": 1,
        },
        size=5,
    )
    assert [d["_id"] for d in docs] == ["doc_fb"] and total == 1
    assert interface.engine.search_multi.call_count == 2
    first_query = interface.engine.search_multi.call_args_list[0].args[0]
    second_query = interface.engine.search_multi.call_args_list[1].args[0]
    assert "ontology_constraint" in first_query
    assert "ontology_constraint" not in second_query
    assert second_query["query"] == "Non-WC Hub Non-West Coast Hub 非西海岸枢纽 入仓怎么收费"
    assert second_query["attribute"] == first_query["attribute"]
    assert second_query["exclude_condition_dicts"] == [{"_id": ["seen_1"]}]
    assert second_query["vector"] == {"value": [0.0, 1.0]}

    # When min_hits_fallback=0, zero hits does NOT trigger a fallback recall.
    interface2 = Mock()
    interface2.embedding_tools.text2embedding.return_value = [1.0, 0.0]
    interface2.engine.search_multi.return_value = ([], 0)
    docs2, total2 = search_data_by_query(
        interface2,
        query="入仓怎么收费",
        ontology_constraint={"name": "Non-WC Hub", "terms": ["Non-WC Hub"], "min_hits_fallback": 0},
    )
    assert docs2 == [] and total2 == 0
    assert interface2.engine.search_multi.call_count == 1
