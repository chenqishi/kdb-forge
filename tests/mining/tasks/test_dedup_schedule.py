"""MySQL schedules, serialized admission, and recovery through the original task API."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import threading
from unittest.mock import Mock

from flask import Flask
import pytest
import requests

from kdb.mining.tasks import dedup_dispatch as dispatch
from kdb.mining.tasks.deduplication import normalize_task_info
from kdb.mining.tasks.submission import dedup_batch as batch


def connector(rows):
    cursor = Mock()
    cursor.fetchall.return_value = rows
    connection = Mock()
    connection.cursor.return_value = cursor
    database = Mock()
    database.get_connection.return_value = connection
    return database, connection, cursor


def config(client, key, value, identifier=1):
    return {'id': identifier, 'client': client, 'user': None, 'item_key': key, 'item_value': value}


def plan(*clients):
    return {'tasks': [normalize_task_info({'client': client, 'policy': 'record_only'}) for client in clients],
            'errors': [], 'disabled_clients': []}


def response(body, status=200):
    result = Mock(status_code=status)
    result.json.return_value = body
    return result


def completed(task_id, status='complete'):
    return {'task_id': task_id, 'status': status, 'run_status': 3 if status == 'complete' else 1,
            'task_result': {'status': status, 'processed': 1}}


def test_schedule_defaults_and_latest_config():
    db, conn, cur = connector([
        config('payoneer', 'enable', '1'), config('payoneer_olive', 'enable', '1', 2),
        config('disabled', 'enable', '1', 3), config('disabled', 'enable', '0', 4),
        config('payoneer', 'record_concurrency', '2', 5),
        config('payoneer', 'record_concurrency', '4', 6),
        config('payoneer', 'unaudited', 'true', 7),
        config('payoneer', 'max_records', 'null', 8),
    ])
    result = batch.load_schedules(db)
    assert [task['client'] for task in result['tasks']] == ['payoneer', 'payoneer_olive']
    assert result['disabled_clients'] == ['disabled'] and result['errors'] == []
    for task in result['tasks']:
        assert task['index'] == task['client']
        assert task['policy'] == 'record_only' and task['candidate_batch_size'] == 60
        assert task['record_concurrency'] == 4 and task['unaudited'] is True
        assert task['only_unchecked'] is True and task['max_records'] is None
        assert task['quality_level'] == 'high' and task['from_type'] == 'chat_auto'
    sql, values = cur.execute.call_args.args
    assert values == ('knowledge_dedup',)
    assert 'IFNULL(del_flag, 0) = 0' in sql and 'user IS NULL' in sql and 'ORDER BY id ASC' in sql
    assert 'rf_ai_role_config' not in sql and 'rf_app_info' not in sql
    cur.close.assert_called_once()
    conn.close.assert_called_once()


def test_schedule_invalid_client_does_not_block_others():
    db, _, _ = connector([config('bad', 'enable', '1'), config('bad', 'record_concurrency', '0', 2),
                           config('good', 'enable', '1', 3), config('disabled', 'policy', 'keep_old', 4)])
    result = batch.load_schedules(db)
    assert [task['client'] for task in result['tasks']] == ['good']
    assert result['errors'][0]['client'] == 'bad'
    restricted = batch.load_schedules(db, ['good'])
    assert len(restricted['tasks']) == 1 and restricted['errors'] == []
    db, _, _ = connector([config('bad', 'enable', '1'), config('bad', 'client', 'another', 2)])
    assert batch.load_schedules(db)['tasks'] == []


def test_schedule_rejects_duplicate_index_scope():
    db, _, _ = connector([config('a', 'enable', '1'), config('a', 'index', 'shared', 2),
                           config('b', 'enable', '1', 3), config('b', 'index', 'shared', 4)])
    result = batch.load_schedules(db)
    assert result['tasks'] == [] and len(result['errors']) == 2


def test_schedule_mysql_failure_is_explicit():
    db = Mock()
    db.get_connection.return_value = None
    with pytest.raises(RuntimeError, match='MySQL unavailable'):
        batch.load_schedules(db)


def test_find_task_uses_index_type_and_recent_submission():
    rows = [{'task_id': 'other', 'task_info': json.dumps({'client': 'elsewhere'})},
            {'task_id': 'segment', 'task_info': {'client': 'target', 'data_type': 'segment'}},
            {'task_id': 'matching', 'task_info': json.dumps({'client': 'alias', 'index': 'target', 'data_type': 'qa'})}]
    db, conn, cur = connector(rows)
    assert dispatch.find_dedup_task(db, {'client': 'target'})['task_id'] == 'matching'
    assert 'run_status IN (0, 2, 4)' in cur.execute.call_args.args[0]
    stamp = '2026-11-24 02:00:00'
    assert dispatch.find_dedup_task(db, {'client': 'target'}, since=stamp,
                                    exclude_task_id='old')['task_id'] == 'matching'
    sql, values = cur.execute.call_args.args
    assert 'create_time >= %s' in sql and 'task_id <> %s' in sql
    assert values == ('knowledge_dedup', stamp, 'old')
    assert conn.close.call_count == 2


@pytest.mark.parametrize('same_index', [True, False])
def test_admission_serializes_manual_submissions(monkeypatch, same_index):
    from kdb.entrypoints.http.tasks import routes
    app = Flask(__name__)
    routes.register_routes(app)
    saved = []
    barrier = threading.Barrier(2)
    monkeypatch.setattr(routes, 'get_task_info', lambda task_id: None)
    monkeypatch.setattr(routes, 'generate_task_id', lambda kind, options: 'task-' + options['client'])
    monkeypatch.setattr(routes, 'insert_task_record', lambda tid, kind, options:
                        saved.append({'task_id': tid, 'options': options}) is None)
    enqueue = Mock()
    monkeypatch.setattr(routes, 'add_task_to_queue', enqueue)
    monkeypatch.setattr(dispatch, 'find_dedup_task', lambda db, options, **kwargs:
                        next((row for row in saved if row['options']['index'] == options['index']), None))

    def submit(client_name):
        barrier.wait(timeout=5)
        with app.test_client() as client:
            return client.post('/start_task', json={'task_type': 'knowledge_dedup',
                'task_info': {'client': client_name, 'index': 'shared' if same_index else client_name}}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(submit, ['a', 'b']))
    assert statuses == ([200, 409] if same_index else [200, 200])
    assert len(saved) == enqueue.call_count == (1 if same_index else 2)


def test_restart_respects_active_scope(monkeypatch):
    from kdb.entrypoints.http.tasks import routes
    app = Flask(__name__)
    routes.register_routes(app)
    monkeypatch.setattr(routes, 'get_task_full_info', lambda tid:
                        {'task_type': 'knowledge_dedup', 'task_info': {'client': 'target'}})
    monkeypatch.setattr(routes.runtime_state, 'task_pid_mapping', {})
    reset, enqueue = Mock(return_value=True), Mock()
    monkeypatch.setattr(routes, 'reset_task_status', reset)
    monkeypatch.setattr(routes, 'add_task_to_queue', enqueue)
    monkeypatch.setattr(dispatch, 'find_dedup_task', lambda *a, **k: {'task_id': 'already-running'})
    result = app.test_client().post('/restart_task', json={'task_id': 'older-failed'})
    assert result.status_code == 409 and result.json['data']['task_id'] == 'already-running'
    reset.assert_not_called()
    enqueue.assert_not_called()
    monkeypatch.setattr(dispatch, 'find_dedup_task', lambda *a, **k: None)
    assert app.test_client().post('/restart_task', json={'task_id': 'older-failed'}).status_code == 200
    assert reset.call_count == enqueue.call_count == 1


def test_scheduler_tracks_existing_task(monkeypatch):
    monkeypatch.setattr(batch, 'find_dedup_task', lambda *a, **k: {'task_id': 'existing'})
    monkeypatch.setattr(batch, 'wait_for_task', lambda url, tid, **k: completed(tid))
    session = Mock()
    result = batch.run_schedules(Mock(), 'http://tasks', plan('a'), session=session)
    assert result['status'] == 'complete' and result['tasks'][0]['reused'] is True
    session.post.assert_not_called()


def test_scheduler_clients_are_sequential_and_failures_isolated(monkeypatch):
    events = []
    monkeypatch.setattr(batch, 'find_dedup_task', lambda *a, **k: None)

    def post(url, json, **kwargs):
        name = json['task_info']['client']
        events.append(('submit', name))
        return response({'code': 0, 'data': {'task_id': name}})

    def wait(url, tid, **kwargs):
        events.append(('wait', tid))
        return completed(tid, 'failed' if tid == 'a' else 'complete')

    monkeypatch.setattr(batch, 'wait_for_task', wait)
    result = batch.run_schedules(Mock(), 'http://tasks', plan('a', 'b'), session=Mock(post=post))
    assert result['status'] == 'failed' and len(result['tasks']) == 2
    assert events == [('submit', 'a'), ('wait', 'a'), ('submit', 'b'), ('wait', 'b')]


def test_submission_timeout_reconciles_without_second_post(monkeypatch):
    lookup = Mock(side_effect=[None, {'task_id': 'accepted-before-timeout', 'run_status': 3}])
    monkeypatch.setattr(batch, 'find_dedup_task', lookup)
    monkeypatch.setattr(batch, 'wait_for_task', lambda url, tid, **k: completed(tid))
    session = Mock()
    session.post.side_effect = requests.ReadTimeout('lost response')
    result = batch.run_schedules(Mock(), 'http://tasks', plan('a'), session=session)
    assert result['status'] == 'complete' and result['tasks'][0]['recovered_submission'] is True
    assert 'since' in lookup.call_args.kwargs
    session.post.assert_called_once()


def test_unconfirmed_submission_stops_new_submissions(monkeypatch):
    monkeypatch.setattr(batch, 'find_dedup_task', lambda *a, **k: None)
    wait = Mock()
    monkeypatch.setattr(batch, 'wait_for_task', wait)
    session = Mock()
    session.post.side_effect = requests.ReadTimeout('lost response')
    result = batch.run_schedules(Mock(), 'http://tasks', plan('a', 'b'), session=session)
    assert result['status'] == 'failed' and len(result['tasks']) == 1
    assert result['tasks'][0]['status'] == 'submission_unknown'
    session.post.assert_called_once()
    wait.assert_not_called()


def test_conflict_response_tracks_existing_task(monkeypatch):
    monkeypatch.setattr(batch, 'find_dedup_task', lambda *a, **k: None)
    monkeypatch.setattr(batch, 'wait_for_task', lambda url, tid, **k: completed(tid))
    session = Mock()
    session.post.return_value = response({'code': 409, 'data': {'task_id': 'manual-task'}}, 409)
    result = batch.run_schedules(Mock(), 'http://tasks', plan('a'), session=session)
    assert result['tasks'][0]['task_id'] == 'manual-task' and result['tasks'][0]['reused'] is True


@pytest.mark.parametrize('outer,inner,expected', [(3, 'complete', 'complete'), (3, 'failed', 'failed'),
                                               (1, 'complete', 'failed'), (-1, 'stopped', 'failed')])
def test_wait_requires_both_completion_statuses(outer, inner, expected):
    session = Mock()
    session.get.return_value = response({'code': 0, 'data': {'run_status': outer,
                                        'task_result': json.dumps({'status': inner})}})
    assert batch.wait_for_task('http://tasks', 'id', session=session)['status'] == expected


def test_wait_recovers_transient_query_failure(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(batch.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(batch.time, 'sleep', lambda seconds: clock.__setitem__(0, clock[0] + seconds))
    session = Mock()
    session.get.side_effect = [requests.ReadTimeout('temporary'),
        response({'code': 0, 'data': {'run_status': 2}}),
        response({'code': 0, 'data': {'run_status': 3, 'task_result': {'status': 'complete'}}})]
    assert batch.wait_for_task('http://tasks', 'id', poll_interval=1, poll_timeout=5,
                               session=session)['status'] == 'complete'
    assert session.get.call_count == 3 and clock[0] == 2


def test_monitor_timeout_does_not_stop_task(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(batch.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(batch.time, 'sleep', lambda seconds: clock.__setitem__(0, clock[0] + seconds))
    session = Mock()
    session.get.return_value = response({'code': 0, 'data': {'run_status': 2}})
    with pytest.raises(TimeoutError, match='remains owned by the service'):
        batch.wait_for_task('http://tasks', 'running-id', poll_interval=1, poll_timeout=2, session=session)
    session.post.assert_not_called()


def test_check_reads_mysql_without_submitting(monkeypatch, capsys):
    from kdb.entrypoints.scheduled import knowledge_dedup as cli
    db, _, _ = connector([config('payoneer', 'enable', '1'), config('payoneer_olive', 'enable', '1', 2)])
    monkeypatch.setattr(cli, 'MySQLConnector', lambda path: db)
    run = Mock()
    monkeypatch.setattr(cli, 'run_schedules', run)
    assert cli.main(['--check']) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['check_only'] is True and len(report['tasks']) == 2
    run.assert_not_called()
