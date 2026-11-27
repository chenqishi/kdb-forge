import pytest
from kdb.retrieval.ingestion.conflict_check import compare_candidates


def test_local_filter_precedes_rerank_and_preserves_scores():
    from unittest.mock import Mock
    current = {'data_type': 'qa', 'title': 'Bol 配送时效', 'content': '三个工作日内送达'}
    irrelevant = {'_id': 'unrelated', 'data_type': 'qa', 'title': 'Payoneer 条约'}
    low = {'_id': 'low', 'data_type': 'qa', 'title': 'Bol 账户'}
    high = {'_id': 'high', 'data_type': 'qa', 'title': 'Bol 配送', 'content': current['content']}
    rerank = Mock(return_value=[.01, .8])
    judge_many = Mock(return_value=[{'relation': 'duplicate', 'evidence': {
        'current': current['content'], 'related': high['content']}}])
    result = compare_candidates(current, [irrelevant, low, high], rerank, None,
                                threshold=.1, min_shared_topics=1, judge_many=judge_many)
    rerank.assert_called_once_with(current, [low, high])
    judge_many.assert_called_once_with(current, [high])
    assert result['candidate_count'] == 3 and result['filtered_count'] == 2
    assert result['judged_count'] == 1
    assert result['filter_details'][0]['relevance_score'] is None
    assert result['filter_details'][1]['related_id'] == 'low'
    assert result['filter_details'][1]['relevance_score'] == .01
    assert result['similarity_info'][0]['relevance_score'] == .8


def test_duplicate_evidence_checked_and_type_boundaries():
    current = {'_id': 'new', 'data_type': 'qa', 'content': '一般两周'}
    candidates = [{'_id': 'a', 'data_type': 'qa', 'content': '时效两周内'},
                  {'_id': 'b', 'data_type': 'segment', 'content': '一般两周'}]
    result = compare_candidates(current, candidates, lambda c, rows: [0.8],
        lambda c, r: {'relation': 'duplicate', 'reason': '时效一致',
                      'evidence': {'current': '两周', 'related': '两周'}})
    assert result['status'] == 'complete'
    assert result['candidate_count'] == 1
    assert result['similarity_info'][0]['related_id'] == 'a'
    assert result['similarity_info'][0]['relation'] == 'duplicate'


def test_unverifiable_quote_is_uncertain_and_errors_are_visible():
    current = {'data_type': 'qa', 'content': '七天'}
    candidate = {'_id': 'x', 'data_type': 'qa', 'content': '三十天'}
    result = compare_candidates(current, [candidate], lambda c, rows: [0.7],
        lambda c, r: {'relation': 'conflict', 'evidence': {'current': '虚构', 'related': '三十天'}})
    assert result['similarity_info'][0]['relation'] == 'uncertain'
    def broken(c, rows):
        raise RuntimeError('unavailable')
    failed = compare_candidates(current, [candidate], broken, lambda c, r: {})
    assert failed['status'] == 'failed'
    assert failed['errors'][0]['stage'] == 'rerank'


def test_different_is_not_persisted():
    result = compare_candidates({'data_type': 'qa'}, [{'_id': 'x', 'data_type': 'qa'}],
        lambda c, rows: [0.9], lambda c, r: {'relation': 'different'})
    assert result['judged_count'] == 1
    assert result['similarity_info'] == []


@pytest.mark.parametrize('kind', ['qa', 'segment'])
def test_judge_uses_only_knowledge_text(monkeypatch, kind):
    import copy
    import json
    from unittest.mock import Mock
    from kdb.retrieval.ingestion.conflict_models import ModelGateway
    from kdb.shared.clients import structured_llm

    response = Mock()
    response.json.return_value = {'choices': [{'message': {'content': '{"relation":"different"}'}}],
                                 'usage': {'total_tokens': 10}}
    post = Mock(return_value=response)
    monkeypatch.setattr(structured_llm.requests, 'post', post)
    models = ModelGateway({'llm': {'endpoint': 'https://example.invalid', 'api_key': 'test', 'model': 'test'}})
    current = {'data_type': kind, 'title': '甲平台广告申请' if kind == 'qa' else None,
               'content': '可以提交工单'}
    candidate = {'data_type': kind, 'title': '乙平台广告申请' if kind == 'qa' else None,
                 'content': '可以填写表单'}
    models.judge(current, candidate)
    initial_request = copy.deepcopy(post.call_args.kwargs['json'])
    metadata = {'_id': 'some-id', 'insert_time': '2026-11-20 00:00:00', 'platform': 'same-platform',
                'ext_info': {'from_chat_history': '来源中称两者是同一业务', 'from_file_name': '相同文件',
                             'source_quote': '来源说可以合并'},
                'similarity_info': [{'relation': 'duplicate'}]}
    current.update(copy.deepcopy(metadata))
    candidate.update(copy.deepcopy(metadata))
    before = copy.deepcopy((current, candidate))
    models.judge(current, candidate)
    assert post.call_args.kwargs['json'] == initial_request
    assert json.loads(initial_request['messages'][1]['content']) == {
        'current': {'title': current['title'], 'content': current['content']},
        'related': {'title': candidate['title'], 'content': candidate['content']},
    }
    assert (current, candidate) == before
    assert models.usage['llm'] == {'calls': 2, 'total_tokens': 20}


def test_increment_batch_uses_same_type_and_reports_truncation():
    from kdb.retrieval.ingestion.conflict_check import check_batch
    record = {'_id': 'new', 'data_type': 'qa', 'content': '两周'}
    candidates = [{'_id': str(i), 'data_type': 'qa', 'content': '两周'} for i in range(3)]
    candidates += [{'_id': 'segment', 'data_type': 'segment', 'content': '两周'}]
    result = check_batch([record], candidates, lambda r, rows, limit: rows[:limit],
                         lambda r, rows: [0.9] * len(rows),
                         lambda r, row: {'relation': 'duplicate', 'evidence': {'current': '两周', 'related': '两周'}},
                         limit=2)[0]
    assert result['status'] == 'complete'
    assert result['truncated'] is True
    assert len(result['similarity_info']) == 2


def test_rerank_preserves_candidate_order_and_usage(monkeypatch):
    from kdb.retrieval.ingestion import conflict_models
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {'output': {'results': [{'index': 1, 'relevance_score': 0.9},
                                           {'index': 0, 'relevance_score': 0.2}]},
                    'usage': {'total_tokens': 12}}
    monkeypatch.setattr(conflict_models.requests, 'post', lambda *a, **kw: Response())
    usage = {}
    scores = conflict_models.rerank_candidates({'title': '问题'}, [{'title': 'a'}, {'title': 'b'}],
                  endpoint='https://example.invalid', api_key='test', usage=usage)
    assert scores == [0.2, 0.9]
    assert usage == {'calls': 1, 'total_tokens': 12}


def test_policy_conflict_requires_shared_effective_scope():
    current = {'data_type': 'qa', 'content': '德国仓可以发货'}
    old = {'_id': 'old', 'data_type': 'qa', 'content': '德国仓不可以发货'}
    judge = lambda *a: {'relation': 'conflict', 'scope_confirmed': True, 'scope_kind': 'policy',
                        'evidence': {'current': '德国仓可以发货', 'related': '德国仓不可以发货'}}
    result = compare_candidates(current, [old], lambda *a: [.9], judge)
    assert result['similarity_info'][0]['relation'] == 'uncertain'
    assert result['similarity_info'][0]['evidence']['current'] == current['content']


def test_rerank_chunks_long_items_without_omission(monkeypatch):
    from kdb.retrieval.ingestion import conflict_models
    calls = []
    def request(query, docs, **kw):
        calls.append((query, docs))
        assert len(query.encode()) <= 120
        assert all(len(d.encode()) <= 120 for d in docs)
        assert sum(len(query.encode()) + len(d.encode()) for d in docs) <= 480
        return [.7] * len(docs)
    monkeypatch.setattr(conflict_models, '_rerank_request', request)
    record = {'content': '中文长文本' * 120}
    scores = conflict_models.rerank_candidates(record, [record, record], endpoint='test', api_key='test',
                                              max_input_bytes=120, max_request_bytes=480)
    assert scores == [.7, .7]
    assert len(calls) > 2


def test_bad_evidence_shape_is_uncertain_instead_of_model_success_or_crash():
    result = compare_candidates({'data_type': 'qa', 'content': '两周'},
        [{'_id': 'old', 'data_type': 'qa', 'content': '两周'}], lambda *a: [.9],
        lambda *a: {'relation': 'duplicate', 'evidence': [{'current': '两周', 'related': '两周'}]})
    assert result['status'] == 'complete'
    assert result['similarity_info'][0]['relation'] == 'uncertain'
    assert result['similarity_info'][0]['evidence'] == {}
