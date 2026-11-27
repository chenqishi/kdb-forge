import copy
import json
import sys
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask

from kdb.mining.tasks import deduplication as tasks
from kdb.retrieval.ingestion.conflict_jobs import DedupJob
from kdb.retrieval.ingestion.conflict_store import KnowledgeStore, fingerprint
from tests.retrieval.test_conflict_jobs import Models, Store, row
from tests.retrieval.test_batched_dedup import batch_http


@pytest.fixture
def task_environment(monkeypatch, tmp_path):
    defaults = {'audit_result': -1, 'quality_level': 'high', 'from_type': 'chat_auto'}
    records = [row('old', 1, **{**defaults, 'audit_result': 1}),
               row('reviewed', 2, **{**defaults, 'audit_result': 1}),
               row('new', 3, **defaults),
               row('low', 3, **{**defaults, 'quality_level': 'low'}),
               row('document', 3, **{**defaults, 'from_type': 'pdf'}),
               row('checked', 3, **defaults, similarity_info=[]),
               row('legacy', 3, **defaults, simility_info=[]),
               row('complete', 3, **defaults),
               row('segment', 3, **defaults, data_type='segment'),
               row('deleted', 3, **{**defaults, 'del_flag': 1})]
    records[7]['dedup_check'] = {'status': 'complete', 'fingerprint': fingerprint(records[7])}
    store = Store(records)
    store.index = 'payoneer_olive'
    store.interface.engine = SimpleNamespace(scroll_search=Mock(side_effect=lambda query, **kw:
        iter(copy.deepcopy([r for r in store.rows.values() if r['data_type'] == query['attribute']['data_type']
                            and r.get('del_flag', 0) == 0]))))
    store.scan = MethodType(KnowledgeStore.scan, store)
    models = Models()
    models.usage = {'llm': {'total_tokens': 42}, 'rerank': {'total_tokens': 7}}
    models.judge = Mock(wraps=models.judge)
    models.rerank = Mock(wraps=models.rerank)
    job = DedupJob(store, models)
    factory = Mock(return_value=job)
    updater = Mock()
    updater.update_task_result.return_value = True
    updater.update_task_stage.return_value = True
    updater.update_task_run_status.return_value = True
    monkeypatch.setattr(tasks, 'build_dedup_job', factory)
    monkeypatch.setattr(tasks, 'TaskStatusUpdater', Mock(return_value=updater))
    monkeypatch.delenv('KDB_DEDUP_CONFIG', raising=False)
    return SimpleNamespace(job=job, store=store, models=models, factory=factory, updater=updater, root=tmp_path)


def test_defaults_and_explicit_options():
    options = tasks.normalize_task_info({'client': 'payoneer_olive'})
    assert options['index'] == 'payoneer_olive'
    assert (options['data_type'], options['unaudited'], options['quality_level'], options['from_type']) == ('qa', True, 'high', 'chat_auto')
    assert options['only_unchecked'] and options['policy'] == 'keep_old'
    assert options['max_records'] is None and options['limit'] == 60
    assert not options['dry_run'] and not options['estimate_only']
    assert options['batch_size'] == 100 and options['candidate_batch_size'] == 20
    assert options['record_concurrency'] == 4
    overridden = tasks.normalize_task_info({'client': 'client', 'index': 'kb', 'data_type': 'segment',
        'unaudited': False, 'quality_level': None, 'from_type': None, 'only_unchecked': False,
        'policy': 'record_only', 'max_records': 10, 'limit': 20, 'threshold': 0.2,
        'since': '2026-10-01', 'until': '2026-11-01'})
    assert overridden['index'] == 'kb' and overridden['from_type'] is None
    assert not overridden['unaudited'] and not overridden['only_unchecked']


@pytest.mark.parametrize('value', [{}, {'client': ''}, {'client': 'a,b'}, {'client': '*'},
    {'client': 'kb', 'index': ''}, {'client': 'kb', 'limit': True}, {'client': 'kb', 'threshold': float('nan')},
    {'client': 'kb', 'quality_level': 'bad'}, {'client': 'kb', 'from_type': ' '},
    {'client': 'kb', 'since': 'bad-date'}, {'client': 'kb', 'since': '2026-11-01', 'until': '2026-10-01'},
    {'client': 'kb', 'unexpected': True}, {'client': 'kb', 'record_concurrency': 0},
    {'client': 'kb', 'record_concurrency': 5}, {'client': 'kb', 'record_concurrency': True}])
def test_invalid_options(value):
    with pytest.raises(ValueError):
        tasks.normalize_task_info(value)


def test_task_defaults_delete_only_selected_new_duplicate(task_environment, tmp_path):
    env = task_environment
    before = copy.deepcopy(env.store.rows)
    result = tasks.run_task(tmp_path, 'task-1', {'client': 'payoneer_olive'})
    assert result['status'] == 'complete' and result['selected_count'] == result['processed'] == 1
    assert env.store.rows['new']['del_flag'] == 1
    assert all(env.store.rows[key] == before[key] for key in before if key != 'new')
    assert result['actions'] == {'soft_delete_duplicate': 1}
    assert result['usage']['llm']['total_tokens'] == 42
    assert result['usage']['rerank']['total_tokens'] == 7
    assert env.updater.update_task_run_status.call_args.args[1] == 3
    query = env.store.interface.engine.scroll_search.call_args.args[0]
    assert query['attribute'] == {'data_type': 'qa', 'del_flag': 0, 'audit_result': -1,
                                  'quality_level': 'high', 'from_type': 'chat_auto'}
    assert env.factory.call_args.args == ('payoneer_olive',)
    assert env.factory.call_args.kwargs['config_path'] == str(tmp_path / 'config' / 'knowledge_dedup.json')
    assert Path(result['artifacts']['results']).stat().st_size > 0
    with open(result['artifacts']['selection']) as handle:
        selected = [json.loads(line) for line in handle]
    assert [r['_id'] for r in selected] == ['new']


@pytest.mark.parametrize('mode', ['estimate_only', 'dry_run'])
def test_estimate_and_dry_run_do_not_write_knowledge(task_environment, tmp_path, mode):
    env = task_environment
    before = copy.deepcopy(env.store.rows)
    result = tasks.run_task(tmp_path, 'preview', {'client': 'payoneer_olive', mode: True})
    assert result['status'] == 'complete' and result['estimate']['estimated']
    assert env.store.rows == before and env.store.changes == []
    if mode == 'estimate_only':
        env.models.judge.assert_not_called()
        env.models.rerank.assert_not_called()


def test_no_match_records_empty_results_and_is_not_selected_again(task_environment, tmp_path):
    env = task_environment
    env.models.relation = 'different'
    result = tasks.run_task(tmp_path, 'task-1', {'client': 'payoneer_olive'})
    assert result['status'] == 'complete'
    assert env.store.rows['new']['similarity_info'] == []
    assert env.store.rows['new']['dedup_check']['status'] == 'complete'
    calls = env.models.judge.call_count
    again = tasks.run_task(tmp_path, 'task-1', {'client': 'payoneer_olive'})
    assert again['selected_count'] == again['processed'] == 0
    assert env.models.judge.call_count == calls
    assert again['artifacts']['summary'] != result['artifacts']['summary']


def test_failed_check_remains_retryable(task_environment, tmp_path):
    env = task_environment
    env.models.rerank.side_effect = RuntimeError('model unavailable')
    failed = tasks.run_task(tmp_path, 'retry', {'client': 'payoneer_olive'})
    assert failed['status'] == 'failed' and failed['failed'] == 1
    assert env.store.rows['new']['del_flag'] == 0
    assert 'similarity_info' not in env.store.rows['new']
    assert env.store.rows['new']['dedup_check']['status'] == 'failed'
    env.models.rerank.side_effect = None
    succeeded = tasks.run_task(tmp_path, 'retry', {'client': 'payoneer_olive'})
    assert succeeded['status'] == 'complete' and succeeded['selected_count'] == 1
    assert env.store.rows['new']['del_flag'] == 1


def test_default_processes_all_selected_records_in_batches(task_environment, tmp_path):
    env = task_environment
    env.store.rows = {str(i): row(str(i), 2, audit_result=-1, quality_level='high', from_type='chat_auto')
                      for i in range(501)}
    env.store.recall = Mock(return_value=[])
    result = tasks.run_task(tmp_path, 'all-records', {'client': 'payoneer_olive'})
    assert result['status'] == 'complete' and result['selected_count'] == result['processed'] == 501
    assert not result['selection_truncated']
    assert all(record['similarity_info'] == [] for record in env.store.rows.values())


def test_explicit_record_limit_is_reported(task_environment):
    env = task_environment
    env.store.rows['new2'] = row('new2', 4, audit_result=-1, quality_level='high', from_type='chat_auto')
    result = tasks.estimate_task({'client': 'payoneer_olive', 'max_records': 1}, env.root)
    assert result['selected_count'] == 1 and result['selection_truncated']
    assert result['estimate']['total_tokens'] == result['estimate']['input_tokens'] + result['estimate']['output_tokens']
    env.models.judge.assert_not_called()
    assert env.store.changes == []


def test_failed_status_persistence_prevents_processing(task_environment, tmp_path):
    env = task_environment
    env.updater.update_task_result.return_value = False
    result = tasks.run_task(tmp_path, 'bad-sql', {'client': 'payoneer_olive'})
    assert result['status'] == 'failed' and 'persist' in result['error']
    env.factory.assert_not_called()
    assert env.store.changes == []


def test_http_submission_and_estimation(monkeypatch):
    from contextlib import nullcontext
    from kdb.entrypoints.http.tasks import routes
    app = Flask(__name__)
    routes.register_routes(app)
    monkeypatch.setattr(routes, 'dedup_submission_guard', lambda *args, **kwargs: nullcontext(None))
    monkeypatch.setattr(routes, 'generate_task_id', Mock(return_value='task-1'))
    monkeypatch.setattr(routes, 'get_task_info', Mock(return_value=None))
    insert, enqueue = Mock(return_value=True), Mock()
    monkeypatch.setattr(routes, 'insert_task_record', insert)
    monkeypatch.setattr(routes, 'add_task_to_queue', enqueue)
    estimate = Mock(return_value={'estimate': {'estimated': True}, 'selected_count': 5})
    monkeypatch.setattr(routes, 'estimate_task', estimate)
    client = app.test_client()
    payload = {'task_type': 'knowledge_dedup', 'task_info': {'client': 'payoneer_olive'}}
    response = client.post('/start_task', json=payload)
    assert response.status_code == 200 and response.json['data']['task_id'] == 'task-1'
    stored = insert.call_args.args[2]
    assert stored['policy'] == 'keep_old' and stored['from_type'] == 'chat_auto' and stored['unaudited']
    assert enqueue.call_args.args == ('task-1', 'knowledge_dedup', stored)
    response = client.post('/task_access', json=payload)
    assert response.status_code == 200 and response.json['data']['selected_count'] == 5
    assert enqueue.call_count == insert.call_count == 1
    for invalid in ({'data_type': 'qa'}, {'client': ''}, {'client': 'a,b'}, {'client': 'kb', 'batch_size': 0}):
        for route in ('/start_task', '/task_access'):
            assert client.post(route, json={'task_type': 'knowledge_dedup', 'task_info': invalid}).status_code == 400
    assert enqueue.call_count == insert.call_count == 1


def test_task_process_launch_uses_existing_runtime(monkeypatch, tmp_path):
    from kdb.mining.tasks import processes
    root = tmp_path / 'run directory'
    root.mkdir()
    monkeypatch.setattr(processes.runtime_state, 'script_base_dir', str(root))
    popen = Mock(return_value=SimpleNamespace(pid=1234))
    monkeypatch.setattr(processes.subprocess, 'Popen', popen)
    info = {'client': 'payoneer_olive'}
    assert processes.start_mining_task('knowledge_dedup', info, 'task-1') == 1234
    cmd = popen.call_args.args[0]
    assert cmd[:3] == [sys.executable, '-m', 'kdb.entrypoints.cli.knowledge_dedup_task']
    assert cmd[cmd.index('--script-dir') + 1] == str(root)
    assert json.loads(cmd[cmd.index('--task-info') + 1]) == info
    assert popen.call_args.kwargs['cwd'] == str(root)
    assert 'PYTHONPATH' in popen.call_args.kwargs['env']


@pytest.mark.parametrize('failed', [False, True])
def test_cli_reports_success_and_failure(task_environment, tmp_path, capsys, failed):
    from kdb.entrypoints.cli.knowledge_dedup_task import main
    if failed:
        task_environment.models.rerank.side_effect = RuntimeError('down')
    code = main(['--script-dir', str(tmp_path), '--task-id', 'cli-task', '--task-info',
                 json.dumps({'client': 'payoneer_olive', 'dry_run': True})])
    assert code == (1 if failed else 0)
    report = json.loads(capsys.readouterr().out)
    assert report['status'] == ('failed' if failed else 'complete')


def test_progress_is_throttled_independently_of_read_batch(task_environment, monkeypatch):
    env = task_environment
    env.store.rows = {str(i): row(str(i), 2, audit_result=-1, quality_level='high', from_type='chat_auto')
                      for i in range(120)}
    elapsed = [0]
    monkeypatch.setattr(tasks, 'time', SimpleNamespace(monotonic=lambda: elapsed[0],
        perf_counter=lambda: elapsed[0], process_time=lambda: 0))

    def recall(*args):
        elapsed[0] += 1
        return []

    env.store.recall = recall
    result = tasks.run_task(env.root, 'throttle', {'client': 'payoneer_olive', 'batch_size': 100, 'record_concurrency': 1})
    published = [json.loads(call.args[1]) for call in env.updater.update_task_result.call_args_list]
    # Start, selection, every 30 seconds, completion. Crossing 100 does not trigger another write.
    assert [r['processed'] for r in published] == [0, 0, 30, 60, 90, 120, 120]
    assert result['processed'] == 120 and result['failed'] == result['skipped'] == 0


def test_task_with_real_batch_adapter_preserves_jsonl_schema(task_environment, batch_http):
    env = task_environment
    model, calls, handler = batch_http
    env.job.models = model
    model.rerank = lambda current, rows: [.9] * len(rows)
    env.store.rows = {'new': row('new', 3, audit_result=-1, quality_level='high', from_type='chat_auto'),
                      **{str(i): row(str(i), 1, audit_result=1) for i in range(60)}}
    handler.side_effect = lambda p, n: {'results': [
        {'candidate_id': item['candidate_id'], 'relation': 'duplicate', 'reason': '完整等价',
         'evidence': {'current': '两周', 'related': '两周'}} for item in reversed(p['candidates'])]}
    before = copy.deepcopy(env.store.rows)
    result = tasks.run_task(env.root, 'batch-format', {'client': 'payoneer_olive'})
    assert result['status'] == 'complete' and result['processed'] == 1
    assert len(calls) == 3 and result['usage']['llm']['calls'] == 3
    assert result['usage']['llm']['total_tokens'] == 120
    assert env.store.rows['new']['del_flag'] == 1
    assert all(env.store.rows[key] == value for key, value in before.items() if key != 'new')
    with Path(result['artifacts']['results']).open() as handle:
        report = json.loads(next(handle))
        assert next(handle, None) is None
    assert report['candidate_count'] == report['judged_count'] == len(report['candidate_ids']) == 60
    assert 'candidates' not in report
    fields = {'related_id', 'related_data_type', 'relation', 'relevance_score', 'reason', 'evidence', 'shared_topics'}
    assert all(set(relation) == fields for relation in report['similarity_info'])
    assert report['current']['similarity_info'] == report['similarity_info']
    published = json.loads(env.updater.update_task_result.call_args.args[1])
    assert published == json.loads(json.dumps(result))


@pytest.mark.parametrize('force', [False, True])
def test_stop_dedup_updates_status_and_result_atomically(monkeypatch, force):
    from kdb.entrypoints.http.tasks import routes
    process = Mock()
    if force:
        process.wait.side_effect = [routes.psutil.TimeoutExpired(3), None]
    monkeypatch.setattr(routes.psutil, 'pid_exists', lambda pid: True)
    monkeypatch.setattr(routes.psutil, 'Process', lambda pid: process)
    monkeypatch.setattr(routes.runtime_state, 'task_pid_mapping', {'task': 123})
    monkeypatch.setattr(routes, 'release_task_resources', Mock())
    monkeypatch.setattr(routes, 'get_task_info', lambda task_id: {'task_type': 'knowledge_dedup',
        'task_result': {'status': 'running', 'processed': 158, 'failed': 2, 'usage': {'llm': {'calls': 9}}}})
    save = Mock(return_value=True)
    monkeypatch.setattr(routes, 'update_task_status', save)
    app = Flask(__name__)
    app.add_url_rule('/stop_task', view_func=routes.stop_task, methods=['POST'])
    response = app.test_client().post('/stop_task', json={'task_id': 'task'})
    assert response.status_code == 200 and response.json['code'] == 0
    assert save.call_args.args == ('task', 1, '手动停止')
    result = json.loads(save.call_args.kwargs['task_result'])
    assert result['status'] == 'stopped' and result['processed'] == 158
    assert result['usage']['llm']['calls'] == 9
    assert process.kill.call_count == int(force)
    assert process.wait.call_count == 1 + int(force)


def test_update_task_status_optional_result_is_one_transaction(monkeypatch):
    from kdb.mining.tasks import records
    connector = Mock()
    monkeypatch.setattr(records.runtime_state, 'mysql_connector', connector)
    connection = connector.get_connection.return_value
    cursor = connection.cursor.return_value
    assert records.update_task_status('task', 1, '手动停止', task_result='{"status":"stopped"}')
    query, params = cursor.execute.call_args.args
    assert 'task_result = %s' in query and 'run_status = %s' in query
    assert params[-2:] == ['{"status":"stopped"}', 'task']
    connection.commit.assert_called_once()
    assert records.update_task_status('task', 2, '正常运行')
    assert 'task_result' not in cursor.execute.call_args.args[0]
