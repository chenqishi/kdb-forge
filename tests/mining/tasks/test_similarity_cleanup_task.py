from contextlib import nullcontext
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from flask import Flask
import pytest

from kdb.mining.tasks import similarity_cleanup as tasks
from tests.retrieval.test_similarity_cleanup import MemoryStore, row, edge


@pytest.fixture
def environment(monkeypatch, tmp_path):
    store = MemoryStore([row('old', 1, similarity_info=[edge('new')]), row('new', 2)])
    updater = Mock()
    monkeypatch.setattr(tasks, 'build_similarity_cleanup_store', Mock(return_value=store))
    monkeypatch.setattr(tasks, 'TaskStatusUpdater', Mock(return_value=updater))
    return SimpleNamespace(store=store, updater=updater, root=tmp_path)


@pytest.mark.parametrize('extra', [
    {'client': ''}, {'index': '*'}, {'data_type': 'all'}, {'audit_result': 1},
    {'relations': ['uncertain']}, {'relations': []}, {'relations': ['conflict', 'conflict']},
    {'dry_run': 'false'}, {'batch_size': 0}, {'batch_size': 501}, {'keep_rule': 'random'},
])
def test_strict_options(extra):
    with pytest.raises(ValueError):
        tasks.normalize_task_info({'client': 'test', **extra})


def test_cleanup_task_writes_results_and_zero_usage(environment):
    env = environment
    result = tasks.run_task(env.root, 'cleanup', {'client': 'test'})
    assert result['status'] == 'complete' and result['deleted'] == 1 and result['failed'] == 0
    assert result['results'][0]['id'] == 'old' and result['results'][0]['retained_id'] == 'new'
    assert all(value['total_tokens'] == value['calls'] == 0 for value in result['usage'].values())
    assert result['parameters']['relations'] == ['duplicate', 'overlap', 'conflict']
    assert result['parameters']['quality_level'] == 'high'
    assert Path(result['artifacts']['plan']).exists() and Path(result['artifacts']['journal']).exists()
    assert json.loads(Path(result['artifacts']['results']).read_text())['status'] == 'deleted'
    env.store.engine.close.assert_called_once()
    assert env.updater.update_task_run_status.call_args.args[1] == 3


def test_cleanup_readonly_estimate_and_dry_run(environment):
    env = environment
    estimate = tasks.estimate_task({'client': 'test'}, env.root)
    assert estimate['planned_delete_count'] == 1 and estimate['estimate']['total_tokens'] == 0
    env.store.client.bulk.assert_not_called()
    result = tasks.run_task(env.root, 'preview', {'client': 'test', 'dry_run': True})
    assert result['status'] == 'complete' and result['deleted'] == 0
    assert result['results'][0]['status'] == 'planned'
    assert not Path(result['artifacts']['journal']).exists()


def test_cleanup_failure_status_and_pre_write_sql_failure(environment):
    env = environment
    env.store.client.indices.refresh.side_effect = RuntimeError('refresh failed')
    result = tasks.run_task(env.root, 'failure', {'client': 'test'})
    assert result['status'] == 'failed' and result['deleted'] == 1
    assert env.updater.update_task_run_status.call_args.args[1] == 1
    env.updater.update_task_result.return_value = False
    env.store.client.bulk.reset_mock()
    result = tasks.run_task(env.root, 'no-sql', {'client': 'test'})
    assert result['status'] == 'failed' and 'persist' in result['error']
    env.store.client.bulk.assert_not_called()


def test_cleanup_progress_is_throttled(environment, monkeypatch):
    env = environment
    env.store.rows = {str(i): row(str(i), i + 1, similarity_info=[edge('keep')]) for i in range(10)}
    env.store.rows['keep'] = row('keep', 20)
    monkeypatch.setattr(tasks, 'time', SimpleNamespace(monotonic=lambda: 1, perf_counter=lambda: 1, process_time=lambda: 0))
    result = tasks.run_task(env.root, 'throttle', {'client': 'test', 'batch_size': 1})
    assert result['deleted'] == 10
    assert env.updater.update_task_result.call_count == 3  # Start, completed plan, completed task.


def test_http_cleanup_validation_estimation_and_busy_scope(environment, monkeypatch):
    from kdb.entrypoints.http.tasks import routes
    from kdb.mining.tasks import dedup_dispatch
    app = Flask(__name__)
    routes.register_routes(app)
    monkeypatch.setattr(routes.runtime_state, 'script_base_dir', str(environment.root))
    monkeypatch.setattr(routes, 'get_task_info', lambda tid: None)
    monkeypatch.setattr(routes, 'generate_task_id', lambda *args: 'cleanup')
    insert, enqueue = Mock(return_value=True), Mock()
    monkeypatch.setattr(routes, 'insert_task_record', insert)
    monkeypatch.setattr(routes, 'add_task_to_queue', enqueue)
    monkeypatch.setattr(dedup_dispatch, 'find_dedup_task', lambda *args, **kwargs: None)
    payload = {'task_type': tasks.TASK_TYPE, 'task_info': {'client': 'test'}}
    client = app.test_client()
    assert client.post('/start_task', json=payload).status_code == 200
    assert insert.call_args.args[2]['keep_rule'] == 'approved_then_newest'
    estimate = client.post('/task_access', json=payload)
    assert estimate.status_code == 200 and estimate.json['data']['planned_delete_count'] == 1
    for endpoint in ('/start_task', '/task_access'):
        assert client.post(endpoint, json={**payload, 'task_info': {'client': 'test', 'relations': ['uncertain']}}).status_code == 400
    monkeypatch.setattr(dedup_dispatch, 'find_dedup_task', lambda *a, **kw:
                        {'task_id': 'dedup', 'task_type': 'knowledge_dedup'})
    conflict = client.post('/start_task', json=payload)
    assert conflict.status_code == 409 and conflict.json['data']['task_id'] == 'dedup'
    assert insert.call_count == enqueue.call_count == 1
    monkeypatch.setattr(routes, 'get_task_full_info', lambda tid: payload)
    monkeypatch.setattr(routes.runtime_state, 'task_pid_mapping', {})
    assert client.post('/restart_task', json={'task_id': 'cleanup'}).status_code == 409


def test_cleanup_process_and_cli(environment, monkeypatch, capsys):
    from kdb.mining.tasks import processes
    from kdb.entrypoints.cli.knowledge_similarity_cleanup_task import main
    monkeypatch.setattr(processes.runtime_state, 'script_base_dir', str(environment.root))
    popen = Mock(return_value=SimpleNamespace(pid=42))
    monkeypatch.setattr(processes.subprocess, 'Popen', popen)
    assert processes.start_mining_task(tasks.TASK_TYPE, {'client': 'test'}, 't') == 42
    assert popen.call_args.args[0][2] == 'kdb.entrypoints.cli.knowledge_similarity_cleanup_task'
    assert main(['--script-dir', str(environment.root), '--task-id', 'cli', '--task-info',
                 json.dumps({'client': 'test', 'dry_run': True})]) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'complete'


def test_cleanup_stop_updates_both_statuses(monkeypatch):
    from kdb.entrypoints.http.tasks import routes
    app = Flask(__name__)
    routes.register_routes(app)
    monkeypatch.setattr(routes.runtime_state, 'task_pid_mapping', {'cleanup': 42})
    monkeypatch.setattr(routes.psutil, 'pid_exists', lambda pid: True)
    monkeypatch.setattr(routes.psutil, 'Process', lambda pid: Mock())
    monkeypatch.setattr(routes, 'release_task_resources', Mock())
    monkeypatch.setattr(routes, 'get_task_info', lambda tid:
                        {'task_type': tasks.TASK_TYPE, 'task_result': {'status': 'running', 'deleted': 3}})
    update = Mock(return_value=True)
    monkeypatch.setattr(routes, 'update_task_status', update)
    assert app.test_client().post('/stop_task', json={'task_id': 'cleanup'}).status_code == 200
    result = json.loads(update.call_args.kwargs['task_result'])
    assert result['status'] == 'stopped' and result['deleted'] == 3
    assert update.call_args.args[1] == 1


def test_scheduler_does_not_mistake_cleanup_for_dedup(monkeypatch):
    from kdb.mining.tasks.submission import dedup_batch
    from tests.mining.tasks.test_dedup_schedule import plan, response
    monkeypatch.setattr(dedup_batch, 'find_dedup_task', lambda *a, **kw: None)
    waiting = Mock()
    monkeypatch.setattr(dedup_batch, 'wait_for_task', waiting)
    session = Mock()
    session.post.return_value = response({'code': 409, 'data':
        {'task_id': 'cleanup', 'task_type': tasks.TASK_TYPE}}, 409)
    report = dedup_batch.run_schedules(Mock(), 'http://test', plan('test'), session=session)
    assert report['status'] == 'failed' and report['tasks'][0]['status'] == 'busy'
    waiting.assert_not_called()


def test_submission_guard_checks_both_task_types(monkeypatch):
    from kdb.mining.tasks import dedup_dispatch
    from tests.mining.tasks.test_dedup_schedule import connector
    db, _, cursor = connector([{'task_id': 'cleanup', 'task_type': tasks.TASK_TYPE,
                                'task_info': {'client': 'test'}}])
    monkeypatch.setattr(dedup_dispatch.runtime_state, 'mysql_connector', db)
    for kind in dedup_dispatch.KNOWLEDGE_TASK_TYPES:
        with dedup_dispatch.dedup_submission_guard(kind, {'client': 'test'}) as busy:
            assert busy['task_id'] == 'cleanup'
        assert cursor.execute.call_args.args[1] == dedup_dispatch.KNOWLEDGE_TASK_TYPES
