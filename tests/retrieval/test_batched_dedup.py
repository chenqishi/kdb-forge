import copy
import json
from unittest.mock import Mock

import pytest

from kdb.retrieval.ingestion.conflict_check import compare_candidates
from kdb.retrieval.ingestion.conflict_models import ModelGateway
from kdb.shared.clients import structured_llm


@pytest.fixture
def batch_http(monkeypatch):
    calls = []
    handler = Mock(side_effect=lambda payload, n: {'results': [
        {'candidate_id': item['candidate_id'], 'relation': 'different'}
        for item in reversed(payload['candidates'])]})

    def post(url, **kwargs):
        body = kwargs['json']
        payload = json.loads(body['messages'][1]['content'])
        calls.append((payload, body))
        result = handler(payload, len(calls))
        finish_reason = 'stop'
        if isinstance(result, tuple):
            result, finish_reason = result
        if not isinstance(result, str):
            result = json.dumps(result, ensure_ascii=False)
        response = Mock()
        response.json.return_value = {'choices': [{'message': {'content': result}, 'finish_reason': finish_reason}],
                                     'usage': {'prompt_tokens': 30, 'completion_tokens': 10, 'total_tokens': 40}}
        return response

    monkeypatch.setattr(structured_llm.requests, 'post', post)
    model = ModelGateway({'llm': {'endpoint': 'https://example.invalid', 'api_key': 'test',
                                'model': 'test', 'max_tokens': 1500}})
    return model, calls, handler


@pytest.mark.parametrize('batch_size,output_budget,expected_sizes', [
    (20, 6000, [20, 20, 20]), (60, 16384, [60]), (60, 6000, [22, 22, 16]),
    (60, 131072, [60]),
])
@pytest.mark.parametrize('thinking', [None, False, True])
def test_sixty_candidates_use_three_requests_and_ignore_metadata(batch_http, batch_size, output_budget, expected_sizes, thinking):
    model, calls, handler = batch_http
    model.config['llm'].update(candidate_batch_size=batch_size, batch_max_tokens=output_budget)
    if thinking is not None:
        model.config['llm']['enable_thinking'] = thinking
    current = {'title': '材料', 'content': '营业执照', '_id': 'new', 'ext_info': {'secret': '来源对话'}}
    candidates = [dict(current, _id=str(i)) for i in range(60)]
    before = copy.deepcopy((current, candidates))
    assert model.judge_many(current, candidates) == [{'relation': 'different'}] * 60
    assert len(calls) == len(expected_sizes)
    assert [len(p['candidates']) for p, _ in calls] == expected_sizes
    assert model.usage['llm'] == {'calls': len(calls), 'input_tokens': 30 * len(calls),
                                'output_tokens': 10 * len(calls), 'total_tokens': 40 * len(calls)}
    for payload, request in calls:
        assert set(payload['current']) == {'title', 'content'}
        assert all(set(item) == {'title', 'content', 'candidate_id'} for item in payload['candidates'])
        assert request['max_tokens'] == output_budget
        assert request['response_format'] == {'type': 'json_object'}
        if thinking is None:
            assert 'enable_thinking' not in request
        else:
            assert request['enable_thinking'] is thinking
    assert (current, candidates) == before


@pytest.mark.parametrize('raw,finish', [
    ('{} {}', 'stop'), ('{} explanation', 'stop'), ('{"results":[]', 'stop'),
    ('{"x":1,"x":2}', 'stop'), ('{"x":NaN}', 'stop'), ('[]', 'stop'),
    (' ', 'stop'), ('{}', 'length'), ('{}', 'content_filter'), (None, 'stop'),
])
def test_strict_json_rejects_ambiguous_or_incomplete_responses(raw, finish):
    with pytest.raises(structured_llm.StructuredResponseError):
        structured_llm.parse_response(raw, finish)


def test_json_fence_is_accepted():
    assert structured_llm.parse_response('```json\n{"results":[]}\n```', 'stop') == {'results': []}


@pytest.mark.parametrize('bad', ['{} {}', '{"results":[', ('{"results":[]}', 'length'), ' '])
@pytest.mark.parametrize('retry_whole_batch', [False, True])
def test_malformed_batch_splits_once_and_counts_all_usage(batch_http, bad, retry_whole_batch):
    model, calls, handler = batch_http
    model.config['llm']['retry_whole_batch'] = retry_whole_batch
    valid = handler.side_effect
    handler.side_effect = lambda p, n: bad if n == 1 else valid(p, n)
    result = model.judge_many({'content': 'a'}, [{'content': str(i)} for i in range(20)])
    assert result == [{'relation': 'different'}] * 20
    expected_sizes = [20, 20] if retry_whole_batch else [20, 10, 10]
    assert [len(p['candidates']) for p, _ in calls] == expected_sizes
    assert model.usage['llm']['calls'] == len(expected_sizes)
    assert model.usage['llm']['retries'] == len(expected_sizes) - 1
    assert model.usage['llm']['failed_batches'] == 1
    assert model.usage['llm']['total_tokens'] == 40 * len(expected_sizes)


@pytest.mark.parametrize('invalid', [None, {'relation': 'duplicate', 'reason': 'same', 'evidence': []},
                                   {'relation': 'typo'}, {'relation': 'different', 'reason': 4}])
@pytest.mark.parametrize('retry_whole_batch', [False, True])
def test_missing_or_invalid_items_retry_only_failed_ids(batch_http, invalid, retry_whole_batch):
    model, calls, handler = batch_http
    model.config['llm']['retry_whole_batch'] = retry_whole_batch
    valid = handler.side_effect

    def respond(payload, number):
        body = valid(payload, number)
        if number == 1:
            body['results'] = [row for row in body['results'] if row['candidate_id'] != 'c1']
            if invalid is not None:
                body['results'].append({'candidate_id': 'c1', **invalid})
        return body

    handler.side_effect = respond
    assert model.judge_many({}, [{}] * 4) == [{'relation': 'different'}] * 4
    assert [[row['candidate_id'] for row in p['candidates']] for p, _ in calls] == [
        ['c0', 'c1', 'c2', 'c3'], ['c0', 'c1', 'c2', 'c3'] if retry_whole_batch else ['c1']]
    assert 'c1:' in calls[1][0]['validation_errors']


@pytest.mark.parametrize('identifier', ['c0', 'unknown', 1])
def test_duplicate_or_unknown_ids_invalidate_whole_batch(batch_http, identifier):
    model, calls, handler = batch_http
    valid = handler.side_effect
    handler.side_effect = lambda p, n: ({'results': [
        {'candidate_id': 'c0', 'relation': 'different'},
        {'candidate_id': identifier, 'relation': 'different'}]} if n == 1 else valid(p, n))
    assert model.judge_many({}, [{}] * 4) == [{'relation': 'different'}] * 4
    assert [len(p['candidates']) for p, _ in calls] == [4, 2, 2]


def test_unrecoverable_failure_is_not_different(batch_http):
    model, calls, handler = batch_http
    handler.side_effect = lambda *args: '{} {}'
    current = {'data_type': 'qa', 'content': 'a'}
    candidates = [{'_id': str(i), 'data_type': 'qa', 'content': 'b'} for i in range(20)]
    result = compare_candidates(current, candidates, lambda c, rows: [.9] * len(rows),
                                model.judge, judge_many=model.judge_many)
    assert result['status'] == 'failed'
    assert result['judged_count'] == 0
    assert result['evaluated_ids'] == []
    assert len(result['errors']) == 20
    assert len(calls) == 3
    assert model.usage['llm']['total_tokens'] == 120


@pytest.mark.parametrize('kind', ['qa', 'segment'])
@pytest.mark.parametrize('count', [5, 60])
def test_reordered_batch_preserves_external_comparison_format(batch_http, kind, count):
    model, calls, handler = batch_http
    model.config['llm'].update(candidate_batch_size=60, batch_max_tokens=16384)
    current = {'_id': 'new', 'data_type': kind, 'title': '2026版本', 'content': '办理需要营业执照'}
    relations = (['duplicate', 'overlap', 'conflict', 'different', 'uncertain'] * 12)[:count]
    candidates = [{'_id': str(i), 'data_type': kind, 'title': '2026版本', 'content': '需要营业执照'} for i in range(count)]
    verdicts = [{'relation': relation, 'reason': '测试理由',
                 'evidence': {'current': '需要营业执照', 'related': '需要营业执照'},
                 'scope_confirmed': True, 'scope_kind': 'policy', 'effective_scope': '2026版本'}
                for relation in relations]
    handler.side_effect = lambda p, n: {'results': [
        {'candidate_id': item['candidate_id'], **verdicts[int(item['candidate_id'][1:])]}
        for item in reversed(p['candidates'])]}
    rerank = lambda c, rows: [.8] * len(rows)
    baseline = compare_candidates(current, candidates, rerank, lambda c, r: copy.deepcopy(verdicts[int(r['_id'])]))
    batched = compare_candidates(current, candidates, rerank, model.judge, judge_many=model.judge_many)
    assert batched == baseline
    assert len(calls) == 1
    assert [row['relation'] for row in batched['similarity_info']] == [r for r in relations if r != 'different']


def test_budget_splitting_does_not_truncate_text(batch_http):
    model, calls, handler = batch_http
    model.config['llm'].update(batch_max_input_bytes=8000, batch_max_tokens=1024)
    candidates = [{'content': '知识' * 300 + str(i)} for i in range(5)]
    results = model.judge_many({'content': '当前'}, candidates)
    assert results == [{'relation': 'different'}] * 5
    sent = [row['content'] for p, _ in calls for row in p['candidates']]
    assert sent == [row['content'] for row in candidates]
    for p, request in calls:
        assert len(request['messages'][0]['content'].encode()) + len(request['messages'][1]['content'].encode()) <= 8000
        assert len(p['candidates']) <= 3
    calls.clear()
    result = model.judge_many({}, [{'content': '超长' * 9000}])
    assert isinstance(result[0], ValueError)
    assert calls == []


def test_filters_run_before_batch_judgment(batch_http):
    model, calls, handler = batch_http
    current = {'_id': 'new', 'data_type': 'qa', 'content': '两周办理'}
    candidates = [{'_id': 'low', 'data_type': 'qa', 'content': '两周'},
                  {'_id': 'pass', 'data_type': 'qa', 'content': '两周办理'},
                  {'_id': 'segment', 'data_type': 'segment', 'content': '两周办理'}]
    result = compare_candidates(current, candidates, lambda *args: [.01, .9], model.judge,
                                threshold=.1, judge_many=model.judge_many)
    assert result['candidate_count'] == 2
    assert result['filtered_count'] == 1
    assert result['evaluated_ids'] == ['pass']
    assert len(calls) == 1 and len(calls[0][0]['candidates']) == 1


def test_fast_layer_batches_only_llm_candidates(batch_http):
    from types import SimpleNamespace
    from kdb.shared.similarity.knowledge import SimilityTools
    from kdb.retrieval.ingestion.deduplication import find_duplicates
    model, calls, handler = batch_http
    tools = SimilityTools()
    tools.simility_llm_model.config.update(model.config['llm'])
    tools.is_simility_knowledge = Mock(side_effect=AssertionError('single-pair path must not run'))
    current = {'_id': 'new', 'data_type': 'qa', 'title': '同标题', 'content': '共同内容',
               'title_embedding': [1, 0], 'content_embedding': [1, 0]}
    exact = dict(current, _id='exact')
    candidates = [dict(current), exact] + [dict(current, _id=str(i), content='共同内容' + str(i),
                                              title_embedding=[.8, .6], content_embedding=[.8, .6]) for i in range(2)]
    candidates += [dict(current, _id='segment', data_type='segment')]
    handler.side_effect = lambda p, n: {'results': [
        {'candidate_id': item['candidate_id'], 'duplicate': True,
         'evidence': {'current': '共同内容', 'related': '共同内容'}} for item in reversed(p['candidates'])]}
    interface = SimpleNamespace(process_one_data=lambda r: True, search_data=lambda *a, **kw: candidates,
                                simility_tools=tools)
    result = find_duplicates(interface, current, index_name='kb', is_need_llm=True)
    assert [r['_id'] for r in result] == ['new', 'exact', '0', '1']
    assert len(calls) == 1 and len(calls[0][0]['candidates']) == 2
    tools.is_simility_knowledge.assert_not_called()


def test_document_names_batch_and_preserve_format(batch_http):
    from types import SimpleNamespace
    from kdb.retrieval.ingestion.document_dedup import check_document
    model, calls, handler = batch_http
    names = [f'文档v{i}' for i in range(21)]
    store = SimpleNamespace(index='kb', file_names=lambda: names,
                            file_records=lambda name: [{'_id': name, 'data_type': 'segment'}])
    handler.side_effect = lambda p, n: {'results': [
        {'candidate_id': row['candidate_id'], 'same_document': True, 'reason': '版本不同'}
        for row in reversed(p['candidates'])]}
    report = check_document(store, model, '文档v22', '解析文本', content_check=False)
    baseline = check_document(store, SimpleNamespace(usage={}, names=lambda *a: {'same_document': True, 'reason': '版本不同'}),
                              '文档v22', '解析文本', content_check=False)
    assert {k: v for k, v in report.items() if k != 'usage'} == {k: v for k, v in baseline.items() if k != 'usage'}
    assert [len(p['candidates']) for p, _ in calls] == [20, 1]


def test_invalid_document_boolean_cannot_replace_documents(batch_http):
    from types import SimpleNamespace
    from kdb.retrieval.ingestion.document_dedup import check_document
    model, calls, handler = batch_http
    handler.side_effect = lambda p, n: {'results': [
        {'candidate_id': row['candidate_id'], 'same_document': 'false'} for row in p['candidates']]}
    store = SimpleNamespace(index='kb', file_names=lambda: ['old'], patch=Mock(), file_records=Mock())
    with pytest.raises(ValueError):
        check_document(store, model, 'new', '解析文本', content_check=False)
    store.patch.assert_not_called()
    store.file_records.assert_not_called()
    assert len(calls) == 2


@pytest.mark.parametrize('policy', ['record_only', 'keep_new', 'keep_old'])
def test_partial_batch_failure_preserves_knowledge(batch_http, policy):
    from tests.retrieval.test_conflict_jobs import Store, row
    from kdb.retrieval.ingestion.conflict_jobs import DedupJob
    model, calls, handler = batch_http
    handler.side_effect = lambda p, n: {'results': [
        {'candidate_id': item['candidate_id'], 'relation': 'duplicate', 'reason': '完整等价',
         'evidence': {'current': '两周', 'related': '两周'}}
        for item in p['candidates'] if item['candidate_id'] == 'c0']}
    model.rerank = lambda c, rows: [.9] * len(rows)
    store = Store([row('old'), row('other'), row('new', 2)])
    before = copy.deepcopy(store.rows)
    result = DedupJob(store, model).run([row('new', 2)], policy=policy)
    assert result['failed'] == 1
    assert store.rows['new']['dedup_check']['status'] == 'failed'
    assert 'similarity_info' not in store.rows['new']
    assert store.rows['new']['del_flag'] == 0
    assert store.rows['old'] == before['old'] and store.rows['other'] == before['other']
    assert result['results'][0]['actions'] == []
    assert len(calls) == 2


@pytest.mark.parametrize('kind', ['qa', 'segment'])
def test_cli_and_agent_use_batch_and_keep_formats(batch_http, monkeypatch, tmp_path, kind):
    from tests.retrieval.test_conflict_jobs import Store, row
    from kdb.retrieval.ingestion.conflict_jobs import DedupJob
    from kdb.retrieval.application.dedup_tools import DedupHarness
    from kdb.entrypoints.cli import knowledge_dedup as cli
    model, calls, handler = batch_http
    model.rerank = lambda c, rows: [.9] * len(rows)
    handler.side_effect = lambda p, n: {'results': [
        {'candidate_id': item['candidate_id'], 'relation': 'duplicate', 'reason': '完整等价',
         'evidence': {'current': '两周', 'related': '两周'}} for item in p['candidates']]}
    old = [row(str(i), data_type=kind) for i in range(21)]
    current = row('new', 2, data_type=kind)
    store = Store([*old, current])
    job = DedupJob(store, model, min_shared_topics=0)
    principal = {'is_admin': True, 'role': 'leader', 'indices': [store.index]}
    harness = DedupHarness({'enabled': True}, lambda index: job)
    report = harness.call('knowledge_dedup_compare', {'index': store.index, 'data_type': kind, 'id': 'new',
                                                    'candidate_ids': [r['_id'] for r in old]}, principal)
    assert report['status'] == 'complete' and report['judged_count'] == 21
    assert len(calls) == 2
    expected_fields = {'related_id', 'related_data_type', 'relation', 'relevance_score', 'reason', 'evidence', 'shared_topics'}
    assert all(set(item) == expected_fields for item in report['similarity_info'])
    assert 'candidates' not in report
    assert json.loads(json.dumps(report))['similarity_info'] == report['similarity_info']
    calls.clear()
    store.scan = lambda *a, **kw: iter([current])
    monkeypatch.setattr(cli, 'build_job', lambda *a, **kw: job)
    output = tmp_path / 'results.jsonl'
    assert cli.main(['knowledge', '--index', store.index, '--data-type', kind, '--output', str(output), '--dry-run']) == 0
    assert len(calls) == 2
    with output.open() as handle:
        lines = [json.loads(line) for line in handle]
    assert len(lines) == 1
    assert lines[0]['similarity_info'] == report['similarity_info']
    assert set(lines[0]['current']['similarity_info'][0]) == expected_fields
    assert store.changes == []


def test_batch_estimate_uses_candidate_budget():
    from kdb.retrieval.ingestion.conflict_jobs import estimate_tokens
    current = {'content': '短知识'}
    normal = estimate_tokens(current, 60)
    smaller = estimate_tokens(current, 60, {'candidate_batch_size': 10})
    assert normal['output_tokens'] == 3 * 6000
    assert smaller['output_tokens'] == 6 * 6000
    assert estimate_tokens(current, 0)['input_tokens'] == estimate_tokens(current, 0)['output_tokens'] == 0


@pytest.mark.parametrize('evidence', [{}, {'current': '', 'related': ''}, {'current': '虚构', 'related': '虚构'}])
def test_empty_valid_evidence_is_uncertain_not_duplicate(batch_http, evidence):
    model, calls, handler = batch_http
    handler.side_effect = lambda p, n: {'results': [
        {'candidate_id': row['candidate_id'], 'relation': 'duplicate', 'reason': '相似', 'evidence': evidence}
        for row in p['candidates']]}
    report = compare_candidates({'data_type': 'qa', 'content': '真实原文'},
        [{'_id': 'old', 'data_type': 'qa', 'content': '真实原文'}], lambda *args: [.9],
        model.judge, judge_many=model.judge_many)
    assert report['status'] == 'complete' and report['judged_count'] == 1
    assert report['similarity_info'][0]['relation'] == 'uncertain'
    assert report['similarity_info'][0]['evidence'] == {}
    assert len(calls) == 1


@pytest.mark.parametrize('settings', [{'candidate_batch_size': 0}, {'candidate_batch_size': True},
    {'candidate_batch_size': 61}, {'batch_max_tokens': 128}, {'batch_max_tokens': 131073},
    {'batch_max_input_bytes': '48000'}])
def test_invalid_batch_configuration_fails_before_requests(batch_http, settings):
    model, calls, handler = batch_http
    model.config['llm'].update(settings)
    with pytest.raises(ValueError):
        model.judge_many({}, [{}])
    assert calls == [] and model.usage['llm'] == {}


def test_batch_network_failure_counts_unknown_usage(batch_http, monkeypatch):
    import requests
    model, calls, handler = batch_http
    monkeypatch.setattr(structured_llm.requests, 'post', Mock(side_effect=requests.Timeout('timeout')))
    result = model.judge_many({}, [{}] * 20)
    assert all(isinstance(r, requests.Timeout) for r in result)
    assert model.usage['llm'] == {'calls': 3, 'unknown_usage_calls': 3, 'failed_batches': 3, 'retries': 2}


def test_escaped_evidence_keeps_original_text(batch_http):
    model, calls, handler = batch_http
    content = '文件 "C:\\退货"\n请提交订单号和照片。'
    handler.side_effect = lambda p, n: {'results': [{'candidate_id': row['candidate_id'],
        'relation': 'duplicate', 'reason': '原文相同', 'evidence': {'current': content, 'related': content}}
        for row in p['candidates']]}
    current = {'data_type': 'segment', 'content': content}
    report = compare_candidates(current, [dict(current, _id='old')], lambda *a: [.9],
                                model.judge, judge_many=model.judge_many)
    assert report['similarity_info'][0]['relation'] == 'duplicate'
    assert report['similarity_info'][0]['evidence']['current'] == content


def test_legacy_check_batch_uses_model_batch(batch_http):
    from kdb.retrieval.ingestion.conflict_check import check_batch
    model, calls, handler = batch_http
    current = {'_id': 'new', 'data_type': 'qa', 'content': '两周'}
    candidates = [{'_id': str(i), 'data_type': 'qa', 'content': '两周'} for i in range(60)]
    report = check_batch([current], candidates, lambda c, rows, n: rows[:n],
                         lambda c, rows: [.9] * len(rows), model.judge)
    assert report[0]['status'] == 'complete' and report[0]['judged_count'] == 60
    assert len(calls) == 3


def test_progress_failure_does_not_reclassify_skipped_knowledge():
    from tests.retrieval.test_conflict_jobs import Store, Models, row
    from kdb.retrieval.ingestion.conflict_jobs import DedupJob
    store = Store([row('new', 2), row('other', 1)])
    snapshot = row('new', 2, content='changed after selection')
    publish = Mock(side_effect=RuntimeError('progress unavailable'))
    with pytest.raises(RuntimeError, match='progress unavailable'):
        DedupJob(store, Models()).run([snapshot, row('other', 1)], progress=publish)
    assert publish.call_count == 1
    assert publish.call_args.args[0]['skipped'] == 1
    assert publish.call_args.args[0]['failed'] == 0
    assert store.changes == []
