import copy
import json
from unittest.mock import Mock

import pytest

from kdb.entrypoints.cli import chatqa_cleanup as cli
from kdb.retrieval.ingestion.chatqa_cleanup import cleanup_chatqa_batch
from kdb.retrieval.ingestion.conflict_jobs import DedupJob
from kdb.retrieval.ingestion.conflict_store import fingerprint
from kdb.retrieval.ingestion.similarity_cleanup_store import CleanupStore
from tests.retrieval.test_conflict_jobs import Models
from tests.retrieval.test_similarity_cleanup import MemoryStore, row, edge


class BatchStore(MemoryStore):
    def scan_pending(self, kind, quality, batch_size, *, chatqa_task_id):
        for record in super().scan_pending(kind, quality, batch_size):
            if record.get('task_id') == chatqa_task_id and record.get('from_type') == 'chat_auto':
                yield record

    def recall(self, record, limit):
        return [self.read(i) for i in record.get('neighbors', []) if not self.rows[i]['del_flag']]

    def read(self, identifier):
        return copy.deepcopy(self.rows.get(identifier))

    def patch(self, record, fields):
        self.rows[record['_id']].update(copy.deepcopy(fields))
        self.rows[record['_id']]['_seq_no'] += 1

    def refresh_pending(self):
        pass


def seed(identifier, day=10, **extras):
    return row(identifier, day, task_id='batch', from_type='chat_auto', **extras)


@pytest.mark.parametrize('dry_run', [True, False])
def test_whole_batch_prefers_approved_then_newer_and_leaves_unrelated_pairs(tmp_path, dry_run):
    store = BatchStore([
        seed('new1', neighbors=['approved']), row('approved', audit_result=1),
        seed('new2', neighbors=['old']), row('old'),
        seed('new3', 8, neighbors=['new4']), seed('new4', 9),
        row('history', similarity_info=[edge('unrelated')]), row('unrelated'),
        seed('segment', data_type='segment'), seed('mid', quality_level='mid'),
        row('other-source', task_id='batch', from_type='manual', similarity_info=[edge('new2')]),
    ])
    before = copy.deepcopy(store.rows)
    report = cleanup_chatqa_batch(store, 'batch', lambda: DedupJob(store, Models(), min_shared_topics=0),
                                  tmp_path / 'batch', dry_run=dry_run)
    assert report['status'] == 'complete' and report['scanned_count'] == report['analyzed'] == 4
    assert report['planned_delete_count'] == 3 and report['retained_count'] == 3
    if dry_run:
        assert store.rows == before and report['deleted'] == 0
        store.client.indices.refresh.assert_not_called()
        return
    assert report['deleted'] == 3
    for loser, winner in [('new1', 'approved'), ('old', 'new2'), ('new3', 'new4')]:
        assert store.rows[loser]['del_reason'] == 'similarity_cleanup:batch:' + winner
        assert store.rows[loser]['audit_result'] == -1 and store.rows[winner]['del_flag'] == 0
    for identifier in ('history', 'unrelated', 'approved', 'segment', 'mid', 'other-source'):
        assert store.rows[identifier] == before[identifier]
    assert store.rows['new1']['similarity_info'][0]['related_id'] == 'approved'
    journal = tmp_path / 'batch' / 'similarity_cleanup_journal.jsonl'
    assert len(journal.read_text().splitlines()) == 3
    repeat = cleanup_chatqa_batch(store, 'batch', Mock(side_effect=AssertionError),
                                  tmp_path / 'batch')
    assert repeat['analyzed'] == 0 and repeat['reused'] == 2 and repeat['deleted'] == 0
    assert repeat['previously_deleted'] == 3


def test_saved_relations_cross_read_batches_and_uncertain_is_retained(tmp_path):
    rows = [seed('a', 2, similarity_info=[edge('z', 'conflict')])]
    rows.extend(seed(str(i)) for i in range(99))
    rows.extend([seed('z', 12), seed('b', 8, similarity_info=[edge('z', 'overlap')]),
                 seed('c', 7, similarity_info=[edge('z', 'uncertain')])])
    for r in rows:
        r['dedup_check'] = {'status': 'complete', 'fingerprint': fingerprint(r)}
    store = BatchStore(rows)
    result = cleanup_chatqa_batch(store, 'batch', Mock(side_effect=AssertionError), tmp_path / 'batch')
    assert result['reused'] == 103 and result['deleted'] == 2
    assert store.rows['z']['del_flag'] == store.rows['c']['del_flag'] == 0
    assert result['relation_counts'] == {'conflict': 1, 'overlap': 1}


def test_failed_batch_defers_all_deletes_and_retries_only_open_checks(tmp_path):
    store = BatchStore([seed('ok', neighbors=['old']), seed('bad', neighbors=['old']), row('old')])
    models = Models()
    judge = models.judge
    models.judge = lambda cur, other: {} if cur['_id'] == 'bad' else judge(cur, other)
    failed = cleanup_chatqa_batch(store, 'batch', lambda: DedupJob(store, models, min_shared_topics=0),
                                  tmp_path / 'batch')
    assert failed['status'] == 'failed' and failed['first_failure']['id'] == 'bad'
    assert all(not r['del_flag'] for r in store.rows.values())
    retry = cleanup_chatqa_batch(store, 'batch', lambda: DedupJob(store, Models(), min_shared_topics=0),
                                 tmp_path / 'batch')
    assert retry['status'] == 'complete' and retry['reused'] == retry['analyzed'] == 1
    assert retry['deleted'] == 1


def test_task_scope_in_es_and_empty_results_never_fall_back_to_index(monkeypatch, tmp_path):
    from kdb.retrieval.ingestion import similarity_cleanup_store as storage
    hits = [seed('mine'), row('foreign', task_id='else', from_type='chat_auto')]
    scan = Mock(side_effect=lambda *a, **k: (
        {'_source': r, **{key: r[key] for key in ('_id', '_index', '_seq_no', '_primary_term')}} for r in hits))
    monkeypatch.setattr(storage, 'scan', scan)
    store = BatchStore([row('x', similarity_info=[edge('y')]), row('y')])
    assert [r['_id'] for r in CleanupStore.scan_pending(store, 'qa', 'high', 100, chatqa_task_id='batch')] == ['mine']
    filters = scan.call_args.kwargs['query']['query']['bool']['filter']
    assert {'term': {'from_type': 'chat_auto'}} in filters
    assert {'term': {'task_id.keyword': 'batch'}} in filters[-1]['bool']['should']
    assert scan.call_args.kwargs['index'] == store.index
    result = cleanup_chatqa_batch(store, 'empty', Mock(side_effect=AssertionError), tmp_path / 'empty')
    assert result['scanned_count'] == result['deleted'] == result['planned_delete_count'] == 0


def test_cli_receipt_empty_mismatch_failure_and_idempotence(monkeypatch, tmp_path):
    path = tmp_path / 'upload.json'
    receipt = dict(chatqa_task_id='batch', index='test', upload_complete=True,
                   search_config='search.json', insert_success_num=0)
    path.write_text(json.dumps(receipt))
    build = Mock(side_effect=RuntimeError('ES unavailable'))
    monkeypatch.setattr(cli, 'build_store', build)
    with pytest.raises(ValueError):
        cli.finish_upload(path, 'another', 'batch')
    assert cli.finish_upload(path, 'test', 'batch')
    assert json.loads(path.read_text())['similarity_cleanup']['scanned_count'] == 0
    build.assert_not_called()
    receipt['insert_success_num'] = 1
    path.write_text(json.dumps(receipt))
    assert not cli.finish_upload(path, 'test', 'batch')
    assert json.loads(path.read_text())['similarity_cleanup']['error'] == 'ES unavailable'
    store = BatchStore([seed('a')])
    store.rows['a']['dedup_check'] = {'status': 'complete', 'fingerprint': fingerprint(store.rows['a'])}
    monkeypatch.setattr(cli, 'build_store', Mock(return_value=store))
    assert cli.finish_upload(path, 'test', 'batch') and cli.finish_upload(path, 'test', 'batch')
    cli.build_store.assert_called_once_with('test', 'search.json')
    assert json.loads(path.read_text())['similarity_cleanup']['reused'] == 1


def test_partial_upload_retries_same_batch_and_counts_own_exact_ids_once(monkeypatch, tmp_path):
    from kdb.entrypoints.cli import index_upload
    client = Mock()
    client.get.side_effect = lambda id, **kw: {'_source': {'task_id': 'else' if id == 'existing' else 'batch'}}
    uploader = Mock()
    uploader.engine.get_client_by_index.return_value = client
    owned = {'existing'}
    offline = [True]

    def insert(data, **kwargs):
        assert kwargs['create_only'] and kwargs['index_name'] == 'test'
        identifier = data['_id'] = data['title']
        if identifier == 'second' and offline:
            offline.clear()
            raise RuntimeError('interrupted upload')
        if identifier in owned:
            return False, '数据重复'
        owned.add(identifier)
        return True, ''

    uploader.insert_data.side_effect = insert
    monkeypatch.setattr(index_upload, 'SearchDataInterface', lambda **kwargs: uploader)
    records = [dict(title=t, content='answer', data_type='qa', from_type='chat_auto', task_id='batch',
                    quality_level='high', review_decision='accept') for t in ('first', 'second', 'first', 'existing')]
    records.append(dict(records[0], title='gated', quality_level='mid'))
    data_file, result_file = tmp_path / 'records.jsonl', tmp_path / 'upload.json'
    data_file.write_text(''.join(json.dumps(r) + '\n' for r in records))
    args = dict(data_file=str(data_file), config_path='search.json', index_name_assign='test',
                chatqa_task_id='batch', allowed_quality_levels='high', required_review_decision='accept',
                result_file=str(result_file))
    with pytest.raises(RuntimeError, match='interrupted'):
        index_upload.insert_data_to_search_index(**args)
    assert json.loads(result_file.read_text())['upload_complete'] is False
    result = index_upload.insert_data_to_search_index(**args)
    assert result['upload_complete'] and result['insert_success_num'] == 2
    assert result['duplicate_skip_num'] == 2 and result['gate_skip_num'] == 1
    assert owned == {'first', 'second', 'existing'}
