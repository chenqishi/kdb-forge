from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient
from flask import Flask
import pytest
import requests

from kdb.entrypoints.http.retrieval import review_cleanup as review
from kdb.entrypoints.http.retrieval.app import app
from kdb.entrypoints.http.tasks import routes as task_routes
from kdb.mining.tasks import dedup_dispatch, queue, similarity_cleanup as cleanup_task
from tests.retrieval.test_similarity_cleanup import MemoryStore, edge, row


PATH = '/knowledge_similarity_cleanup'


@pytest.fixture
def client():
    return TestClient(app)


def bind_store(monkeypatch, rows):
    store = MemoryStore(rows)
    monkeypatch.setattr(review.runtime, 'SEARCH_DATA_INTERFACE', SimpleNamespace(engine=store.engine))
    monkeypatch.setattr(review, 'CleanupStore', Mock(return_value=store))
    return store


@pytest.mark.parametrize('parameters,quality', [
    ({}, 'high'), ({'cleanup_policy': 'keep_preferred', 'quality_level': None}, None)])
def test_keep_preferred_submits_then_worker_keeps_one(client, monkeypatch, tmp_path, parameters, quality):
    store = bind_store(monkeypatch, [row('a', 1), row('b', 2, similarity_info=[edge('a')])])
    work = Queue()
    monkeypatch.setattr(task_routes.runtime_state, 'task_queue', work)
    monkeypatch.setattr(dedup_dispatch, 'find_dedup_task', Mock(return_value=None))
    monkeypatch.setattr(task_routes, 'get_task_info', Mock(return_value=None))
    monkeypatch.setattr(task_routes, 'insert_task_record', Mock(return_value=True))
    monkeypatch.setattr(queue, 'update_task_status', Mock())
    monkeypatch.setattr(cleanup_task, 'TaskStatusUpdater', Mock())
    monkeypatch.setattr(cleanup_task, 'build_similarity_cleanup_store', Mock(return_value=store))
    task_app = Flask(__name__)
    task_routes.register_routes(task_app)
    task_client = task_app.test_client()
    assert task_client.post(PATH, json={'client': 'test'}).status_code == 404

    def submit(url, *, json, **kwargs):
        assert url == 'http://task-service/start_task'
        response = task_client.post('/start_task', json=json)
        return SimpleNamespace(status_code=response.status_code, json=response.get_json)

    monkeypatch.setenv('KDB_TASK_SERVICE_URL', 'http://task-service/')
    post = Mock(side_effect=submit)
    monkeypatch.setattr(review.requests, 'post', post)
    response = client.post(PATH, json={'client': 'test', **parameters})
    assert response.status_code == 200
    receipt = response.json()['data']
    assert receipt['cleanup_policy'] == 'keep_preferred' and receipt['queue_size'] == 1
    post.assert_called_once()
    review.CleanupStore.assert_not_called()
    assert store.rows['a']['del_flag'] == 0 and store.rows['b']['del_flag'] == 0
    saved = work.get_nowait()
    assert saved['task_id'] == receipt['task_id'] and saved['task_type'] == 'knowledge_similarity_cleanup'
    assert saved['task_info']['quality_level'] == quality
    assert work.empty()
    result = cleanup_task.run_task(tmp_path, saved['task_id'], saved['task_info'])
    assert result['status'] == 'complete' and result['deleted'] == 1
    assert result['results'][0]['id'] == 'a' and result['results'][0]['retained_id'] == 'b'
    assert store.rows['a']['del_flag'] == 1 and store.rows['b']['del_flag'] == 0
    assert store.rows['a']['audit_result'] == store.rows['b']['audit_result'] == -1


def test_reject_marked_uses_own_relations_with_quality_preview_and_replay(client, monkeypatch):
    rows = [row('a'), row('b', similarity_info=[edge('a')]),
            row('c', similarity_info=[edge('d', 'overlap')], quality_level='low'),
            row('d', simility_info=[edge('c', 'conflict')]),
            row('empty', similarity_info=[], simility_info=[edge('a')]),
            row('uncertain', similarity_info=[edge('a', 'uncertain')]),
            row('different', similarity_info=[edge('a', 'different')]),
            row('approved', audit_result=1, similarity_info=[edge('a')]),
            row('already_rejected', audit_result=0, similarity_info=[edge('a')]),
            row('auto', audit_result=2, similarity_info=[edge('a')]),
            row('deleted', del_flag=1, similarity_info=[edge('a')]),
            row('cross', similarity_info=[edge('a', kind='segment')]),
            row('otherkind', data_type='segment', similarity_info=[edge('peer', kind='segment')])]
    store = bind_store(monkeypatch, rows)
    post = Mock(side_effect=AssertionError('direct soft deletion must never submit a task'))
    monkeypatch.setattr(review.requests, 'post', post)
    body = {'client': 'test', 'cleanup_policy': 'reject_marked', 'batch_size': 2}
    preview = client.post(PATH, json={**body, 'dry_run': True, 'quality_level': 'high'}).json()['data']
    assert preview['matched_count'] == 2 and preview['deleted'] == preview['rejected'] == 0
    conflict = client.post(PATH, json={**body, 'dry_run': True, 'relations': ['conflict']}).json()['data']
    assert conflict['matched_count'] == 1 and conflict['deleted'] == conflict['rejected'] == 0
    store.client.bulk.assert_not_called()
    store.client.indices.refresh.assert_not_called()
    response = client.post(PATH, json=body)
    assert response.status_code == 200
    info = response.json()['data']
    assert info['cleanup_policy'] == 'reject_marked' and 'task_id' not in info
    assert info['matched_count'] == info['deleted'] == 3
    assert info['rejected'] == 0 and info['status'] == 'complete'
    assert store.client.bulk.call_count == 2
    store.client.indices.refresh.assert_called_once_with(index='test')
    for original in rows:
        expected = dict(original)
        if original['_id'] in {'b', 'c', 'd'}:
            expected.update(del_flag=1, del_reason='similarity_cleanup:reject_marked', _seq_no=original['_seq_no']+1)
        assert store.rows[original['_id']] == expected
    again = client.post(PATH, json=body).json()['data']
    assert again['deleted'] == again['rejected'] == again['matched_count'] == 0
    segment = client.post(PATH, json={**body, 'data_type': 'segment'}).json()['data']
    assert segment['deleted'] == 1 and segment['rejected'] == 0
    post.assert_not_called()
    store.client.mget.assert_not_called()
    store.engine.close.assert_not_called()


def test_reject_marked_concurrent_audit_and_lost_ack(client, monkeypatch):
    store = bind_store(monkeypatch, [row('a', similarity_info=[edge('x')]), row('b', similarity_info=[edge('x')])])
    body = {'client': 'test', 'cleanup_policy': 'reject_marked', 'batch_size': 1}

    def apply(operations, refresh):
        if operations[0]['update']['_id'] == 'a':
            store.rows['a'].update(audit_result=1, _seq_no=2)
            return store.bulk(operations, refresh)
        store.bulk(operations, refresh)
        raise TimeoutError('lost acknowledgment')

    store.client.bulk.side_effect = apply
    result = client.post(PATH, json=body)
    assert result.status_code == 500
    summary = result.json()['data']
    assert (summary['status'], summary['matched_count'], summary['deleted'],
            summary['skipped'], summary['unconfirmed']) == ('failed', 2, 0, 1, 1)
    assert summary['rejected'] == 0
    assert store.rows['a']['audit_result'] == 1 and store.rows['a']['del_flag'] == 0
    assert store.rows['b']['audit_result'] == -1 and store.rows['b']['del_flag'] == 1
    assert client.post(PATH, json=body).json()['data']['matched_count'] == 0
    assert store.client.bulk.call_count == 2


@pytest.mark.parametrize('code,http_status,status,skipped,failed',
                         [(409, 200, 'partial', 1, 0), (429, 500, 'failed', 0, 1)])
def test_partial_bulk_reports_confirmed_reviews(client, monkeypatch, code, http_status, status, skipped, failed):
    store = bind_store(monkeypatch, [row('a', similarity_info=[edge('x')]), row('b', similarity_info=[edge('x')])])

    def apply(operations, refresh):
        result = store.bulk(operations[:2], refresh)
        result['items'].append({'update': {'_id': 'b', '_index': 'test', 'status': code, 'error': 'not applied'}})
        return result

    store.client.bulk.side_effect = apply
    response = client.post(PATH, json={'client': 'test', 'cleanup_policy': 'reject_marked'})
    assert response.status_code == http_status
    data = response.json()['data']
    assert (data['status'], data['matched_count'], data['deleted'], data['skipped'],
            data['failed'], data['unconfirmed']) == (status, 2, 1, skipped, failed, 0)
    assert data['rejected'] == 0
    assert store.rows['a']['del_flag'] == 1 and store.rows['b']['del_flag'] == 0
    assert store.rows['a']['audit_result'] == store.rows['b']['audit_result'] == -1


@pytest.mark.parametrize('status,reply,expected', [
    (409, {'code': 409, 'msg': 'busy', 'data': {'task_id': 'existing'}}, 409),
    (200, {'code': 0, 'msg': 'ok', 'data': {}}, 502), (None, None, 502)])
def test_task_busy_and_unconfirmed_submission(client, monkeypatch, status, reply, expected):
    post = Mock(side_effect=requests.Timeout() if status is None else None,
                return_value=SimpleNamespace(status_code=status, json=lambda: reply))
    monkeypatch.setattr(review.requests, 'post', post)
    response = client.post(PATH, json={'client': 'test', 'cleanup_policy': 'keep_preferred', 'dry_run': True})
    assert response.status_code == expected
    if status == 409:
        assert response.json() == reply
    assert post.call_args.kwargs['json']['task_info']['dry_run'] is True
    post.assert_called_once()


@pytest.mark.parametrize('body', [{}, {'client': 'test', 'cleanup_policy': 'unknown'},
    {'client': 'test', 'cleanup_policy': 'reject_marked', 'relations': ['uncertain']},
    {'client': 'test', 'index': 'one,two'}, {'client': 'test', 'search_config_path': 'override'}])
def test_rejects_invalid_scope_before_dispatch(client, monkeypatch, body):
    post = Mock()
    monkeypatch.setattr(review.requests, 'post', post)
    assert client.post(PATH, json=body).status_code == 422
    post.assert_not_called()
