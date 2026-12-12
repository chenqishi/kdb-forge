"""Exercise dedup writes with separate realtime and searchable ES state."""
import copy
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kdb.mining.tasks import deduplication as tasks
from kdb.retrieval.application.dedup_tools import DedupHarness
from kdb.retrieval.ingestion.conflict_jobs import DedupJob
from kdb.retrieval.ingestion.conflict_store import KnowledgeStore
from tests.retrieval.test_conflict_jobs import Models, row


@pytest.fixture
def delayed_store(tmp_path):
    rows = {key: row(key, day, audit_result=-1, quality_level='high', from_type='chat_auto')
            for day, key in enumerate(('old', 'new', 'newer'), 1)}
    visible = copy.deepcopy(rows)
    versions = dict.fromkeys(rows, 1)

    def publish(**kwargs):
        assert kwargs == {'index': 'kb'}
        visible.clear()
        visible.update(copy.deepcopy(rows))
        return {'_shards': {'total': 1, 'successful': 1, 'failed': 0}}

    def get(*, index, id):
        assert index == 'kb'
        return {'_id': id, '_source': copy.deepcopy(rows[id]),
                '_seq_no': versions[id], '_primary_term': 1}

    def update(*, index, id, doc, if_seq_no, if_primary_term, refresh):
        assert index == 'kb' and if_seq_no == versions[id] and if_primary_term == 1
        assert isinstance(refresh, bool), 'dedup updates must not wait for the periodic refresh'
        rows[id].update(copy.deepcopy(doc))
        versions[id] += 1
        if refresh:
            publish(index=index)
        return {'result': 'updated'}

    def search(query, **kwargs):
        assert kwargs['index_names'] == 'kb'
        groups = query.get('attribute', {})
        if isinstance(groups, dict):
            groups = [groups]
        return [copy.deepcopy(record) for record in visible.values()
                if any(all(record.get(key) in value if isinstance(value, list) else record.get(key) == value
                           for key, value in group.items()) for group in groups)]

    client = SimpleNamespace(get=Mock(side_effect=get), update=Mock(side_effect=update),
                             indices=SimpleNamespace(refresh=Mock(side_effect=publish)))
    interface = SimpleNamespace(engine=SimpleNamespace(get_client_by_index=lambda index: client,
                                                       scroll_search=search),
                                embedding_tools=SimpleNamespace(text2embedding=lambda text: [1.0]),
                                search_data=search)
    store = KnowledgeStore(interface, 'kb', tmp_path / 'journal.jsonl')
    return SimpleNamespace(store=store, rows=rows, visible=visible, client=client, publish=publish)


def test_metadata_becomes_searchable_once_after_batch(delayed_store):
    env = delayed_store
    job = DedupJob(env.store, Models('different'))
    before = copy.deepcopy(env.rows)
    during = []
    report = job.run([env.store.read('new'), env.store.read('newer')],
                    sink=lambda result: during.append((copy.deepcopy(env.rows), copy.deepcopy(env.visible), result)))
    assert report['status'] == 'complete' and report['processed'] == 2
    assert len(during) == 2
    for realtime, searchable, result in during:
        identifier = result['current']['_id']
        assert realtime[identifier]['dedup_check']['status'] == 'complete'
        assert 'dedup_check' not in searchable[identifier]
        assert result['similarity_info'] == [] and result['actions'] == []
        assert result['status'] == 'complete' and result['applied'] is True
    assert all(call.kwargs['refresh'] is False for call in env.client.update.call_args_list)
    env.client.indices.refresh.assert_called_once_with(index='kb')
    assert {record['_id'] for record in env.store.scan('qa')} == {'old'}
    assert env.visible == env.rows
    assert env.rows['old'] == before['old']
    assert all(env.rows[key]['content'] == before[key]['content'] for key in before)
    env.store.refresh_pending()
    assert env.client.indices.refresh.call_count == 1


@pytest.mark.parametrize('fields', [{'del_flag': 1}, {'content': '修订后的业务规则'}])
def test_destructive_changes_are_visible_to_next_recall(delayed_store, fields):
    env = delayed_store
    env.store.patch(env.store.read('new'), fields)
    candidates = {record['_id']: record for record in env.store.recall(env.store.read('old'))}
    if fields.get('del_flag'):
        assert 'new' not in candidates
    else:
        assert candidates['new']['content'] == fields['content']
    assert env.client.update.call_args.kwargs['refresh'] is True
    env.store.refresh_pending()
    env.client.indices.refresh.assert_not_called()


@pytest.mark.parametrize('failure', [RuntimeError('refresh unavailable'), {'_shards': {'failed': 1}}, {}])
def test_refresh_failure_prevents_task_success_and_can_retry(delayed_store, monkeypatch, tmp_path, failure):
    env = delayed_store
    env.client.indices.refresh.side_effect = [failure]
    updater = Mock()
    monkeypatch.setattr(tasks, 'TaskStatusUpdater', Mock(return_value=updater))
    monkeypatch.setattr(tasks, 'build_dedup_job', Mock(return_value=DedupJob(env.store, Models('different'))))
    result = tasks.run_task(tmp_path, 'refresh-failure', {'client': 'kb', 'policy': 'record_only'})
    assert result['status'] == 'failed' and 'refresh' in result['error']
    assert result['processed'] == 3 and result['failed'] == 0
    assert updater.update_task_run_status.call_args.args[1] == 1
    with open(result['artifacts']['results'], encoding='utf-8') as handle:
        records = [json.loads(line) for line in handle]
    assert len(records) == 3 and all(record['status'] == 'complete' for record in records)
    assert all('dedup_check' not in record for record in env.visible.values())
    env.client.indices.refresh.side_effect = env.publish
    env.store.refresh_pending()
    assert env.visible == env.rows and list(env.store.scan('qa')) == []
    assert env.client.indices.refresh.call_count == 2


def test_dry_run_never_writes_or_refreshes(delayed_store):
    env = delayed_store
    before = copy.deepcopy(env.rows)
    report = DedupJob(env.store, Models('different')).run([env.store.read('new')], dry_run=True)
    assert report['status'] == 'complete'
    assert env.rows == env.visible == before
    env.client.update.assert_not_called()
    env.client.indices.refresh.assert_not_called()


@pytest.mark.parametrize('dry_run', [False, True])
def test_explicit_compare_refreshes_before_return(delayed_store, dry_run):
    env = delayed_store
    job = DedupJob(env.store, Models('different'))
    harness = DedupHarness({'enabled': True}, lambda index: job)
    result = harness.call('knowledge_dedup_compare',
        {'index': 'kb', 'data_type': 'qa', 'id': 'new', 'candidate_ids': ['old'], 'dry_run': dry_run},
        {'role': 'leader', 'is_admin': True, 'indices': ['kb'], 'allow_mutations': True})
    assert result['status'] == 'complete' and result['similarity_info'] == []
    assert 'candidates' not in result
    if dry_run:
        env.client.update.assert_not_called()
        env.client.indices.refresh.assert_not_called()
        assert 'dedup_check' not in env.visible['new']
    else:
        env.client.indices.refresh.assert_called_once_with(index='kb')
        assert env.visible['new']['dedup_check']['status'] == 'partial'
        assert env.visible['new']['similarity_info'] == []
