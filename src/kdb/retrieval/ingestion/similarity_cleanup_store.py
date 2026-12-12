"""ES8 reads and conditional soft deletion of pending knowledge."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from elasticsearch.helpers import scan

from kdb.retrieval.engines.factory import EsSearchInterface
from kdb.retrieval.ingestion.conflict_store import fingerprint, validate_index
from kdb.retrieval.maintenance.auto_audit import load_engine_config_path

FIELDS = ['data_type', 'title', 'content', 'keywords', 'ext_info', 'task_id', 'audit_result',
          'del_flag', 'del_reason', 'insert_time', 'quality_level', 'from_type',
          'similarity_info', 'simility_info', 'dedup_check']


class CleanupStore:
    def __init__(self, engine, index):
        self.engine = engine
        self.index = validate_index(index)
        self.client = engine.get_client_by_index(self.index)

    def scan_pending(self, kind, quality, batch_size, *, fields=FIELDS, chatqa_task_id=None):
        filters = [{'term': {'audit_result': -1}}, {'term': {'del_flag': 0}},
                   {'term': {'data_type': kind}}]
        if quality is not None:
            filters.append({'term': {'quality_level': quality}})
        if chatqa_task_id is not None:
            if not isinstance(chatqa_task_id, str) or not chatqa_task_id.strip():
                raise ValueError('ChatQA batch requires a source task ID')
            fields = list(dict.fromkeys([*fields, 'task_id', 'from_type']))
            filters.extend([{'term': {'from_type': 'chat_auto'}}, {'bool': {'minimum_should_match': 1,
                'should': [{'term': {'task_id.keyword': chatqa_task_id}}, {'term': {'task_id': chatqa_task_id}}]}}])
        rows = scan(self.client, index=self.index, size=batch_size, scroll='5m',
                    query={'query': {'bool': {'filter': filters}}, '_source': fields,
                           'seq_no_primary_term': True})
        try:
            for hit in rows:
                if chatqa_task_id is not None and (hit['_source'].get('task_id') != chatqa_task_id
                        or hit['_source'].get('from_type') != 'chat_auto'):
                    continue
                yield {**hit['_source'], **{key: hit[key] for key in
                       ('_id', '_index', '_seq_no', '_primary_term')}}
        finally:
            rows.close()

    def soft_delete_marked_batch(self, rows):
        operations = []
        for row in rows:
            operations.extend([{'update': {'_index': self.index, '_id': row['_id'],
                               'if_seq_no': row['_seq_no'], 'if_primary_term': row['_primary_term']}},
                               {'doc': {'del_flag': 1, 'del_reason': 'similarity_cleanup:reject_marked'}}])
        bulk = self.client.options(max_retries=0).bulk(operations=operations, refresh=False)
        items = bulk['items']
        if len(items) != len(rows):
            raise RuntimeError('incomplete soft-delete bulk response')
        counts = dict(deleted=0, skipped=0, failed=0)
        for item, row in zip(items, rows):
            update = item['update']
            if update['_id'] != row['_id'] or update['_index'] != self.index:
                raise RuntimeError('soft-delete bulk response does not match requested knowledge')
            if update['status'] == 200 and update.get('result') == 'updated':
                counts['deleted'] += 1
            elif update['status'] in (404, 409) or update.get('result') == 'noop':
                counts['skipped'] += 1
            else:
                counts['failed'] += 1
        return counts

    def read_many(self, ids):
        if not ids:
            return {}
        response = self.client.mget(index=self.index, ids=ids, source_includes=FIELDS, realtime=True)
        if len(response['docs']) != len(ids):
            raise RuntimeError('incomplete cleanup mget response')
        rows = {}
        for identifier, hit in zip(ids, response['docs']):
            if hit.get('_id') != identifier or hit.get('error') or hit.get('_index') != self.index:
                raise RuntimeError('cleanup mget returned an error or wrong document')
            if hit.get('found') is False:
                continue
            rows[identifier] = {**hit['_source'], **{key: hit[key] for key in
                                ('_id', '_index', '_seq_no', '_primary_term')}}
        return rows

    def apply_batch(self, actions, snapshots, task_id, journal):
        ids = sorted({item[key] for item in actions for key in ('id', 'retained_id')})
        current = self.read_many(ids)
        results, ready, operations = [], [], []
        for action in actions:
            valid = True
            for identifier in (action['id'], action['retained_id']):
                old, fresh = snapshots[identifier], current.get(identifier)
                if (not fresh or fresh.get('del_flag') != 0
                        or (fresh['_seq_no'], fresh['_primary_term']) != (old['_seq_no'], old['_primary_term'])
                        or fingerprint(fresh) != old['fingerprint']
                        or any(fresh.get(k) != old.get(k) for k in ('audit_result', 'quality_level', 'data_type'))):
                    valid = False
                    break
            if not valid or current[action['id']].get('audit_result') != -1:
                results.append({**action, 'status': 'skipped', 'detail': 'record_or_survivor_changed'})
                continue
            fields = {'del_flag': 1, 'del_reason': f"similarity_cleanup:{task_id}:{action['retained_id']}"}
            fresh = current[action['id']]
            ready.append((action, fields, fresh))
            operations.extend([{'update': {'_index': self.index, '_id': action['id'],
                'if_seq_no': fresh['_seq_no'], 'if_primary_term': fresh['_primary_term']}}, {'doc': fields}])
        if not ready:
            return results
        path = Path(journal)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as handle:
            for action, fields, fresh in ready:
                handle.write(json.dumps({'task_id': task_id, 'index': self.index,
                    'time': datetime.now(timezone.utc).isoformat(), 'id': action['id'],
                    'retained_id': action['retained_id'], 'before': fresh, 'patch': fields}, ensure_ascii=False) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        try:
            response = self.client.bulk(operations=operations, refresh=False)
            items = response['items']
            if len(items) != len(ready) or any(item.get('update', {}).get('_id') != action['id']
                                              for item, (action, _, _) in zip(items, ready)):
                raise RuntimeError('incomplete cleanup bulk response')
        except Exception as exc:
            # A timeout can happen after a successful write. Read our exact marker; never retry blindly.
            confirmed = self.read_many([action['id'] for action, _, _ in ready])
            for action, fields, _ in ready:
                row = confirmed.get(action['id'], {})
                success = all(row.get(key) == value for key, value in fields.items())
                results.append({**action, 'status': 'deleted' if success else 'failed',
                                'detail': 'reconciled_after_bulk_error' if success else str(exc)})
            return results
        for item, (action, _, _) in zip(items, ready):
            result = item['update']
            status = result.get('status')
            outcome = ('deleted' if status == 200 and result.get('result') == 'updated' else
                       'skipped' if status == 409 else 'failed')
            results.append({**action, 'status': outcome,
                            'detail': 'version_conflict' if status == 409 else str(result.get('error') or '')})
        return results

    def refresh(self):
        response = self.client.indices.refresh(index=self.index)
        if response.get('_shards', {}).get('failed') != 0:
            raise RuntimeError('cleanup result refresh was not confirmed')

    def close(self):
        self.engine.close()


def build_store(index, search_config_path):
    path = load_engine_config_path(None, search_config_path)
    engine = EsSearchInterface(config_path=str(path), maintenance_mode=True)
    try:
        return CleanupStore(engine, index)
    except Exception:
        engine.close()
        raise
