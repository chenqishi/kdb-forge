import copy
import json
import random
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kdb.retrieval.ingestion.similarity_cleanup import plan_cleanup, apply_cleanup, pending
from kdb.retrieval.ingestion.similarity_cleanup_store import CleanupStore


def row(identifier, day=1, **extra):
    return {'_id': identifier, '_index': 'test', '_seq_no': 1, '_primary_term': 1,
            'data_type': 'qa', 'title': identifier, 'content': 'answer-' + identifier,
            'insert_time': f'2026-11-{day:02d} 10:00:00', 'audit_result': -1,
            'quality_level': 'high', 'del_flag': 0, **extra}


def edge(identifier, relation='duplicate', kind='qa'):
    return {'related_id': identifier, 'related_data_type': kind, 'relation': relation, 'reason': 'stored reason'}


class MemoryStore(CleanupStore):
    def __init__(self, rows):
        self.rows = {r['_id']: copy.deepcopy(r) for r in rows}
        client = Mock()
        client.options.return_value = client
        client.mget.side_effect = self.mget
        client.bulk.side_effect = self.bulk
        client.indices.refresh.return_value = {'_shards': {'failed': 0}}
        engine = Mock()
        engine.get_client_by_index.return_value = client
        super().__init__(engine, 'test')

    def mget(self, index, ids, **kwargs):
        docs = []
        for identifier in ids:
            record = self.rows.get(identifier)
            if record is None:
                docs.append({'_id': identifier, '_index': index, 'found': False})
            else:
                docs.append({**{k: v for k, v in record.items() if k.startswith('_')}, 'found': True,
                             '_source': {k: copy.deepcopy(v) for k, v in record.items() if not k.startswith('_')}})
        return {'docs': docs}

    def bulk(self, operations, refresh):
        items = []
        for header, body in zip(operations[::2], operations[1::2]):
            meta = header['update']
            record = self.rows[meta['_id']]
            if (meta['if_seq_no'], meta['if_primary_term']) != (record['_seq_no'], record['_primary_term']):
                result = {'_id': meta['_id'], 'status': 409, 'error': 'version changed'}
            else:
                record.update(body['doc'])
                record['_seq_no'] += 1
                result = {'_id': meta['_id'], 'status': 200, 'result': 'updated'}
            items.append({'update': {'_index': meta['_index'], **result}})
        return {'items': items}

    def scan_pending(self, kind, quality, batch_size, *, fields=None):
        snapshots = copy.deepcopy([r for r in self.rows.values() if pending(r, kind, quality)])
        for snapshot in snapshots:
            yield {k: v for k, v in snapshot.items() if fields is None or k.startswith('_') or k in fields}


def deleted(plan):
    return {a['id']: a['retained_id'] for a in plan['actions']}


@pytest.mark.parametrize('links,expected', [
    ({'a': ['b']}, {'b': 'a'}),
    ({'a': ['b'], 'b': ['a']}, {'b': 'a'}),
    ({'a': ['b'], 'b': ['c']}, {'b': 'a'}),
    ({'a': ['b', 'c'], 'b': ['c']}, {'b': 'a', 'c': 'a'}),
    ({'a': ['b'], 'b': ['c'], 'c': ['a']}, {'b': 'a', 'c': 'a'}),
])
def test_direct_graph_retention_and_one_sided_edges(links, expected):
    store = MemoryStore([row(i, day, similarity_info=[edge(x) for x in links.get(i, [])])
                         for i, day in [('a', 3), ('b', 2), ('c', 1)]])
    plan = plan_cleanup(store)
    assert deleted(plan) == expected
    assert not set(expected).intersection(plan['retained_ids'])


def test_scope_empty_uncertain_and_invalid_targets():
    store = MemoryStore([
        row('a', 5, similarity_info=[edge('uncertain', 'uncertain'), edge('different', 'different'),
            edge('missing'), edge('deleted'), edge('rejected'), edge('segment'), edge('low')]),
        row('uncertain', 4), row('different', 4), row('deleted', del_flag=1), row('rejected', audit_result=0),
        row('segment', data_type='segment'), row('low', quality_level='low'), row('empty', similarity_info=[]),
        row('invalid', similarity_info=[{'related_id': 1, 'relation': 'duplicate'}, None])])
    plan = plan_cleanup(store)
    assert plan['actions'] == [] and plan['selected_count'] == 0
    assert plan['ignored_relation_count'] == 4
    assert len(plan['skipped']) == 5
    assert store.client.bulk.call_count == 0


def test_approved_anchors_and_no_source_restriction():
    store = MemoryStore([row('new', 20, from_type='pdf', simility_info=[edge('approved'), edge('auto')]),
                         row('approved', 1, audit_result=1), row('auto', 2, audit_result=2)])
    plan = plan_cleanup(store)
    assert deleted(plan) == {'new': 'auto'}
    assert plan['retained_ids'] == ['approved', 'auto']
    store = MemoryStore([row('old', 1, from_type='document', simility_info=[edge('new', 'overlap')]),
                         row('new', 2, from_type='chat_auto')])
    assert deleted(plan_cleanup(store)) == {'old': 'new'}


def test_timestamp_and_stale_relationships():
    store = MemoryStore([row('bad', similarity_info=[edge('good')], insert_time='invalid'), row('good', 2),
                        row('stale', 3, similarity_info=[edge('good')], dedup_check={'fingerprint': 'old'})])
    plan = plan_cleanup(store)
    assert plan['actions'] == []
    assert {x['reason'] for x in plan['skipped']} == {'stale_relationships', 'invalid_insert_time'}
    store = MemoryStore([row('a', insert_time='2026-11-01T02:00:00Z', similarity_info=[edge('b')]), row('b')])
    assert deleted(plan_cleanup(store)) == {'a': 'b'}  # Same instant, stable tie break.


@pytest.mark.parametrize('canonical', [[], None, [edge('b', 'uncertain')]])
def test_canonical_field_overrides_legacy(canonical):
    store = MemoryStore([row('a', 1, similarity_info=canonical, simility_info=[edge('b')]), row('b', 2)])
    assert plan_cleanup(store)['actions'] == []


def test_deleted_rows_keep_original_content_relations_and_audit(tmp_path):
    original = row('old', 1, similarity_info=[edge('new', 'conflict')])
    store = MemoryStore([original, row('new', 2)])
    plan = plan_cleanup(store)
    journal = tmp_path / 'journal.jsonl'
    results = list(apply_cleanup(store, plan, task_id='task', journal=journal))
    assert results[0][0]['status'] == 'deleted'
    assert store.rows['old']['del_flag'] == 1 and store.rows['new']['del_flag'] == 0
    for key in ('title', 'content', 'similarity_info', 'audit_result'):
        assert store.rows['old'][key] == original[key]
    entry = json.loads(journal.read_text())
    assert entry['before']['del_flag'] == 0 and entry['retained_id'] == 'new'
    assert store.client.bulk.call_args.kwargs['refresh'] is False
    store.client.indices.refresh.assert_called_once_with(index='test')


@pytest.mark.parametrize('changed', ['old', 'new'])
def test_changed_target_or_keeper_is_skipped(tmp_path, changed):
    store = MemoryStore([row('old', 1, similarity_info=[edge('new')]), row('new', 2)])
    plan = plan_cleanup(store)
    store.rows[changed].update(audit_result=1, _seq_no=2)
    result = list(apply_cleanup(store, plan, task_id='task', journal=tmp_path/'journal'))[0][0]
    assert result['status'] == 'skipped' and store.rows['old']['del_flag'] == 0
    store.client.bulk.assert_not_called()


def test_bulk_partial_failure_and_unknown_response_reconciliation(tmp_path):
    store = MemoryStore([row('a', 1, similarity_info=[edge('keep')]),
                         row('b', 2, similarity_info=[edge('keep')]), row('keep', 3)])
    plan = plan_cleanup(store)

    def timeout_after_one(operations, refresh):
        store.bulk(operations[:2], refresh)
        raise TimeoutError('response lost')

    store.client.bulk.side_effect = timeout_after_one
    batch = list(apply_cleanup(store, plan, task_id='task', journal=tmp_path/'journal'))[0]
    assert sorted(x['status'] for x in batch) == ['deleted', 'failed']
    assert store.client.bulk.call_count == 1
    assert len((tmp_path/'journal').read_text().splitlines()) == 2


def test_bulk_cas_conflict_and_refresh_failure(tmp_path):
    store = MemoryStore([row('old', 1, similarity_info=[edge('new')]), row('new', 2)])
    plan = plan_cleanup(store)

    def race(operations, refresh):
        store.rows['old']['_seq_no'] += 1
        return store.bulk(operations, refresh)

    store.client.bulk.side_effect = race
    result = list(apply_cleanup(store, plan, task_id='t', journal=tmp_path/'j'))[0][0]
    assert result['status'] == 'skipped' and result['detail'] == 'version_conflict'
    store = MemoryStore([row('old', 1, similarity_info=[edge('new')]), row('new', 2)])
    store.client.indices.refresh.return_value = {'_shards': {'failed': 1}}
    with pytest.raises(RuntimeError, match='refresh'):
        list(apply_cleanup(store, plan_cleanup(store), task_id='t', journal=tmp_path/'j2'))
    assert store.rows['old']['del_flag'] == 1  # Confirmed writes are not falsely reported as rolled back.


def test_read_errors_are_not_missing_documents():
    store = MemoryStore([row('a', similarity_info=[edge('missing')])])
    store.client.mget.return_value = None
    store.client.mget.side_effect = RuntimeError('ES unavailable')
    with pytest.raises(RuntimeError, match='ES unavailable'):
        plan_cleanup(store)
    store.client.mget.side_effect = lambda **kw: {'docs': [{'_id': 'a', '_index': 'test', 'error': 'denied'}]}
    with pytest.raises(RuntimeError, match='error'):
        store.read_many(['a'])


def test_scan_uses_source_and_closes_scroll(monkeypatch):
    from kdb.retrieval.ingestion import similarity_cleanup_store as storage
    iterator = Mock()
    iterator.__iter__ = Mock(return_value=iter([]))
    scanning = Mock(return_value=iterator)
    monkeypatch.setattr(storage, 'scan', scanning)
    store = MemoryStore([])
    assert list(CleanupStore.scan_pending(store, 'qa', 'high', 200)) == []
    query = scanning.call_args.kwargs['query']
    assert query['seq_no_primary_term'] is True
    assert 'exists' not in json.dumps(query) and 'embedding' not in json.dumps(query)
    assert {'term': {'audit_result': -1}} in query['query']['bool']['filter']
    iterator.close.assert_called_once()


def test_dry_run_and_repeat_run(tmp_path):
    store = MemoryStore([row('old', 1, similarity_info=[edge('new')]), row('new', 2)])
    plan = plan_cleanup(store)
    assert list(apply_cleanup(store, plan, task_id='t', journal=tmp_path/'j', dry_run=True))[0][0]['status'] == 'planned'
    store.client.bulk.assert_not_called()
    assert not (tmp_path/'j').exists()
    list(apply_cleanup(store, plan, task_id='t', journal=tmp_path/'j'))
    assert plan_cleanup(store)['actions'] == []


def test_order_independence_and_every_deletion_has_final_direct_survivor():
    rng = random.Random(123)
    for _ in range(30):
        identifiers = ['a', 'b', 'c', 'd', 'e']
        links = {name: [other for other in identifiers if other != name and rng.random() < .4] for name in identifiers}
        rows = [row(name, i + 1, similarity_info=[edge(other) for other in links[name]]) for i, name in enumerate(identifiers)]
        plan = plan_cleanup(MemoryStore(rows))
        assert deleted(plan) == deleted(plan_cleanup(MemoryStore(list(reversed(rows)))))
        for identifier, keeper in deleted(plan).items():
            assert keeper in plan['retained_ids'] and keeper not in deleted(plan)
            assert keeper in links[identifier] or identifier in links[keeper]
