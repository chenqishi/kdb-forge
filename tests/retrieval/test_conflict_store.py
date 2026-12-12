import copy
from types import SimpleNamespace
import pytest
from kdb.retrieval.ingestion.conflict_store import KnowledgeStore, fingerprint


@pytest.mark.parametrize('field,initial,changed', [('audit_result', -1, 1),
    ('quality_level', 'high', 'low'), ('from_type', 'chat_auto', 'pdf')])
def test_patch_snapshot_and_version_precondition(tmp_path, field, initial, changed):
    row = {'_id': 'id', 'data_type': 'qa', 'content': 'old', 'audit_result': -1, 'del_flag': 0}
    row[field] = initial
    calls = []
    client = SimpleNamespace(get=lambda **kw: {'_id': 'id', '_source': {k:v for k,v in row.items() if k!='_id'}, '_seq_no': 4, '_primary_term': 2},
        update=lambda **kw: calls.append(kw) or {'result': 'updated'})
    store = KnowledgeStore(SimpleNamespace(engine=SimpleNamespace(get_client_by_index=lambda index: client)), 'kb', tmp_path/'journal.jsonl')
    store.patch(dict(row), {'del_flag': 1})
    assert calls[0]['if_seq_no'] == 4
    assert calls[0]['if_primary_term'] == 2
    assert calls[0]['index'] == 'kb'
    assert (tmp_path/'journal.jsonl').stat().st_size > 0
    stale = dict(row)
    row[field] = changed
    with pytest.raises(RuntimeError, match='changed'):
        store.patch(stale, {'del_flag': 1})
    assert len(calls) == 1


def test_scan_increment_resets_after_content_change_and_includes_unaudited_only():
    row = {'_id': 'a', 'data_type': 'qa', 'content': 'old', 'del_flag': 0}
    row['dedup_check'] = {'status': 'complete', 'fingerprint': fingerprint(row)}
    calls = []
    engine = SimpleNamespace(scroll_search=lambda query, **kw: calls.append((query, kw)) or iter([row]))
    store = KnowledgeStore(SimpleNamespace(engine=engine), 'kb')
    assert list(store.scan('qa', since='2026-10-19', unaudited=True)) == []
    row['content'] = 'changed'
    assert len(list(store.scan('qa'))) == 1
    assert calls[0][0]['attribute'] == {'data_type': 'qa', 'del_flag': 0, 'audit_result': -1}
    assert calls[0][0]['insert_time'] == ['2026-10-19', None]


@pytest.mark.parametrize('kind', ['qa', 'segment'])
def test_online_recall_reviewed_or_high_quality(kind):
    from unittest.mock import Mock
    calls = []
    records = [{'_id': 'self', 'data_type': kind}, {'_id': 'candidate', 'data_type': kind}]
    embed = Mock(return_value=[1.0])
    interface = SimpleNamespace(embedding_tools=SimpleNamespace(text2embedding=embed),
                                search_data=lambda query, **kw: calls.append((query, kw)) or records)
    store = KnowledgeStore(interface, 'kb')
    assert store.recall({'_id': 'self', 'data_type': kind, 'title': 'title', 'content': 'text'}) == [records[1]]
    embed.assert_called_once_with('title\ntext')
    assert len(calls) == 2
    attributes = [{'data_type': kind, 'del_flag': 0, 'audit_result': [0, 1, 2]},
                  {'data_type': kind, 'del_flag': 0, 'quality_level': 'high'}]
    excludes = ['title_embedding', 'content_embedding', 'indexes.embedding', 'image_indexes.embedding']
    assert calls[0][0] == {'query': 'title\ntext', 'attribute': attributes,
                           'source_excludes': excludes, 'score_filters': False}
    assert calls[1][0] == {'vector': {'value': [1.0]}, 'attribute': attributes,
                           'source_excludes': excludes, 'score_filters': False}
    assert all(options == {'size': 61, 'index_names': 'kb'} for _, options in calls)


def test_recall_preserves_semantic_candidates_despite_text_score_scale():
    text = [{'_id': f't{i:02}', 'data_type': 'qa', 'content': 'text match', 'score': 200 - i} for i in range(60)]
    vector = [{'_id': f'v{i:02}', 'data_type': 'qa', 'content': 'semantic match', 'score': 1.9 - i / 1000} for i in range(60)]
    before = copy.deepcopy((text, vector))
    interface = SimpleNamespace(embedding_tools=SimpleNamespace(text2embedding=lambda t: [1.0]),
        search_data=lambda query, **kw: vector if 'vector' in query else text)
    result = KnowledgeStore(interface, 'kb').recall({'_id': 'self', 'data_type': 'qa', 'content': 'new'})
    ids = {row['_id'] for row in result}
    assert len(result) == len(ids) == 60
    assert {'v02', 'v25'} <= ids
    assert sum(identifier.startswith('t') for identifier in ids) == 30
    assert sum(identifier.startswith('v') for identifier in ids) == 30
    assert (text, vector) == before


def test_recall_fuses_shared_candidates_once_per_route():
    # Repeated a must not gain more weight than b/c, which each match both routes.
    text = [{'_id': identifier, 'data_type': 'qa'} for identifier in ['self', 'a', 'a', 'b', 'c']]
    vector = [{'_id': identifier, 'data_type': 'qa'} for identifier in ['deleted', 'd', 'b', 'c', 'e']]
    vector[0]['del_flag'] = 1
    interface = SimpleNamespace(embedding_tools=SimpleNamespace(text2embedding=lambda t: [1.0]),
        search_data=lambda query, **kw: vector if 'vector' in query else text)
    result = KnowledgeStore(interface, 'kb').recall({'_id': 'self', 'data_type': 'qa'}, limit=4)
    assert [row['_id'] for row in result] == ['b', 'c', 'a', 'd']


@pytest.mark.parametrize('empty_route', ['text', 'vector', 'both'])
def test_recall_allows_successful_empty_routes(empty_route):
    records = [{'_id': 'candidate', 'data_type': 'qa'}]
    interface = SimpleNamespace(embedding_tools=SimpleNamespace(text2embedding=lambda t: [1.0]),
        search_data=lambda query, **kw: [] if empty_route in {'both', 'vector' if 'vector' in query else 'text'} else records)
    result = KnowledgeStore(interface, 'kb').recall({'data_type': 'qa', 'content': 'offline'}, limit=1)
    assert result == ([] if empty_route == 'both' else records)


@pytest.mark.parametrize('failure', ['embedding', 'text', 'vector'])
def test_recall_failures_do_not_return_partial_candidates(failure):
    from unittest.mock import Mock
    records = [{'_id': 'candidate', 'data_type': 'qa'}]
    interface = SimpleNamespace(
        embedding_tools=SimpleNamespace(text2embedding=lambda t: None if failure == 'embedding' else [1.0]),
        search_data=Mock(side_effect=[RuntimeError('text route failed')] if failure == 'text'
                         else [records, RuntimeError('vector route failed')]))
    with pytest.raises(RuntimeError, match='embedding unavailable' if failure == 'embedding' else 'route failed'):
        KnowledgeStore(interface, 'kb').recall({'data_type': 'qa'})
    if failure == 'embedding':
        interface.search_data.assert_not_called()


@pytest.mark.parametrize('route', ['text', 'vector'])
@pytest.mark.parametrize('invalid', [{'_index': 'other'}, {'data_type': 'segment'}, {'_id': None}])
def test_recall_rejects_invalid_candidates_from_either_route(route, invalid):
    from unittest.mock import Mock
    records = [{'_id': 'candidate', '_index': 'kb', 'data_type': 'qa'}]
    bad = [{**records[0], **invalid}]
    interface = SimpleNamespace(embedding_tools=SimpleNamespace(text2embedding=lambda t: [1.0]),
        search_data=Mock(side_effect=[bad, records] if route == 'text' else [records, bad]))
    with pytest.raises(ValueError, match='out-of-scope|without an ID'):
        KnowledgeStore(interface, 'kb').recall({'data_type': 'qa'})


@pytest.mark.parametrize('limit', [0, -1, 61, True, 1.5, None])
def test_recall_rejects_invalid_budget(limit):
    with pytest.raises(ValueError, match='candidate limit'):
        KnowledgeStore(SimpleNamespace(), 'kb').recall({'data_type': 'qa'}, limit=limit)


from tests.retrieval.test_es8_interface import routed_clients


@pytest.mark.parametrize('kind', ['qa', 'segment'])
def test_candidate_policy_reaches_text_and_knn_prefilters(routed_clients, kind):
    engine, clients = routed_clients
    client = engine.get_client_by_index('qa_one')
    client.search_responses = [{'_shards': {'failed': 0}, 'hits': {'hits': []}}] * 2
    interface = SimpleNamespace(embedding_tools=SimpleNamespace(text2embedding=lambda text: [1, 0, 0]),
                                search_data=engine.search)
    assert KnowledgeStore(interface, 'qa_one').recall({'data_type': kind, 'title': '测试'}) == []
    calls = [kw for name, kw in client.calls if name == 'search']
    expected = {'bool': {'must': [{'bool': {'minimum_should_match': 1, 'should': [
        {'bool': {'must': [{'term': {'data_type': kind}}, {'term': {'del_flag': 0}},
                           {'terms': {'audit_result': [0, 1, 2]}}]}},
        {'bool': {'must': [{'term': {'data_type': kind}}, {'term': {'del_flag': 0}},
                           {'term': {'quality_level': 'high'}}]}},
    ]}}]}}
    assert len(calls) == 2
    assert all(call['query']['bool']['filter'] == [expected] for call in calls)
    assert all('must' not in call['query']['bool'] for call in calls)
    legacy = engine._build_search_query({'query': '测试', 'attribute': [
        {'data_type': kind, 'del_flag': 0, 'audit_result': [0, 1, 2]},
        {'data_type': kind, 'del_flag': 0, 'quality_level': 'high'}]})
    assert legacy['bool']['must'] == [expected] and 'filter' not in legacy['bool']
    assert all(call['source_excludes'] == ['title_embedding', 'content_embedding',
                                           'indexes.embedding', 'image_indexes.embedding'] for call in calls)
    knn = calls[1]['query']['bool']['should'][0]['nested']['query']['knn']
    assert knn['filter'] == expected
    assert knn['k'] == 61


@pytest.mark.parametrize('size,expected_k', [(61, 61), (None, 10)])
def test_native_recall_reaches_requested_topn(routed_clients, size, expected_k):
    engine, clients = routed_clients
    engine.search({'query': '到账', 'vector': {'value': [1, 0, 0]},
                   'attribute': {'data_type': 'qa'}}, size=size, index_names='qa_one')
    calls = [kw for name, kw in clients['serverless'].calls if name == 'search']
    should = calls[-1]['query']['bool']['should']
    vector = next(clause['nested']['query']['knn'] for clause in should if 'nested' in clause)
    assert vector['k'] == expected_k
    assert vector['num_candidates'] >= expected_k


@pytest.mark.parametrize('scroll', [False, True])
def test_incomplete_es_response_cannot_mark_dedup_complete(routed_clients, monkeypatch, scroll):
    from unittest.mock import Mock
    import kdb.retrieval.engines.es8_search_interface as module
    engine, clients = routed_clients
    monkeypatch.setattr(module.time, 'sleep', lambda seconds: None)
    client = clients['serverless']
    client.search = Mock(return_value={'_shards': {'failed': 1}, '_scroll_id': 'partial-scroll', 'hits': {'hits': []}})
    client.clear_scroll = Mock()
    query = {'attribute': {'data_type': 'qa'}}
    with pytest.raises(RuntimeError, match='分片查询失败'):
        if scroll:
            list(engine.scroll_search(query, index_names='qa_one'))
        else:
            engine.search(query, index_names='qa_one')
