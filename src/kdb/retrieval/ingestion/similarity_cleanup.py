"""Choose survivors from existing, direct knowledge relationships without model calls."""
from collections import Counter, defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from kdb.retrieval.ingestion.conflict_store import fingerprint

RELATIONS = ('duplicate', 'overlap', 'conflict')


def pending(record, kind, quality):
    return (record.get('data_type') == kind and record.get('del_flag') == 0
            and record.get('audit_result') == -1
            and (quality is None or record.get('quality_level') == quality))


def relations_for(record, allowed):
    relations, ignored = [], 0
    field = 'similarity_info' if 'similarity_info' in record else 'simility_info'
    values = record.get(field, [])
    if not isinstance(values, list):
        return [], 1
    for item in values:
        if (not isinstance(item, dict) or item.get('relation') not in allowed
                or not isinstance(item.get('related_id'), str) or not item['related_id']
                or item.get('related_data_type') != record.get('data_type')
                or item['related_id'] == record['_id']):
            ignored += 1
            continue
        relations.append({key: item.get(key) for key in ('related_id', 'relation', 'reason')})
    return relations, ignored


def compact(record):
    result = {key: record.get(key) for key in ('_id', '_index', '_seq_no', '_primary_term',
              'data_type', 'audit_result', 'quality_level', 'del_flag', 'insert_time')}
    result['fingerprint'] = fingerprint(record)
    return result


def retention_rank(record):
    approved = record.get('audit_result') in (1, 2)
    try:
        value = datetime.fromisoformat(str(record.get('insert_time')).replace('Z', '+00:00'))
        if value.tzinfo is None:
            value = value.replace(tzinfo=ZoneInfo('Asia/Shanghai'))
        timestamp = value.timestamp()
    except (ValueError, OverflowError):
        if not approved:
            raise ValueError('pending knowledge has no valid insert_time')
        timestamp = 0
    return approved, timestamp, record['_id']


def plan_cleanup(store, *, data_type='qa', quality_level='high', relations=RELATIONS,
                 batch_size=200, progress=None):
    if not relations or not set(relations) <= set(RELATIONS):
        raise ValueError('cleanup only accepts duplicate, overlap and conflict')
    records, edges, skipped = {}, {}, []
    scanned = ignored = 0
    rows = store.scan_pending(data_type, quality_level, batch_size)
    try:
        for record in rows:
            if not pending(record, data_type, quality_level) or record['_index'] != store.index:
                raise ValueError('cleanup scan returned an out-of-scope record')
            scanned += 1
            records[record['_id']] = compact(record)
            found, count = relations_for(record, relations)
            ignored += count
            marker = record.get('dedup_check') or {}
            if isinstance(marker, dict) and marker.get('fingerprint') not in (None, fingerprint(record)):
                skipped.append({'id': record['_id'], 'reason': 'stale_relationships'})
                continue
            for item in found:
                key = tuple(sorted((record['_id'], item['related_id'])))
                # One-sided and mirrored relationships use the same undirected edge.
                previous = edges.get(key)
                if previous is None or RELATIONS.index(item['relation']) < RELATIONS.index(previous['relation']):
                    edges[key] = item
            if progress and scanned % batch_size == 0:
                progress({'stage': 'selecting', 'scanned_count': scanned})
    finally:
        if hasattr(rows, 'close'):
            rows.close()
    referenced = {identifier for pair in edges for identifier in pair}
    missing = sorted(referenced - records.keys())
    for start in range(0, len(missing), batch_size):
        for identifier, record in store.read_many(missing[start:start + batch_size]).items():
            records[identifier] = compact(record)
        if progress:
            progress({'stage': 'loading_relations', 'scanned_count': scanned,
                      'related_loaded': min(start + batch_size, len(missing))})
    ranks = {}
    for identifier in sorted(referenced):
        record = records.get(identifier)
        if (not record or record['_index'] != store.index or record['del_flag'] != 0
                or record['data_type'] != data_type
                or not (record['audit_result'] in (1, 2) or pending(record, data_type, quality_level))):
            skipped.append({'id': identifier, 'reason': 'missing_deleted_rejected_or_out_of_scope'})
            continue
        try:
            ranks[identifier] = retention_rank(record)
        except ValueError:
            skipped.append({'id': identifier, 'reason': 'invalid_insert_time'})
    graph = defaultdict(dict)
    counts = Counter()
    for (left, right), relation in edges.items():
        if left in ranks and right in ranks:
            graph[left][right] = graph[right][left] = relation
            counts[relation['relation']] += 1
    retained, actions = set(), []
    for identifier in sorted(graph, key=ranks.__getitem__, reverse=True):
        record = records[identifier]
        keepers = retained.intersection(graph[identifier])
        if record['audit_result'] in (1, 2) or not keepers:
            retained.add(identifier)
            continue
        keeper = max(keepers, key=ranks.__getitem__)
        relation = graph[identifier][keeper]
        actions.append({'id': identifier, 'retained_id': keeper,
                        'relation': relation['relation'], 'reason': relation['reason']})
    participants = set(graph)
    return {'index': store.index, 'scanned_count': scanned,
            'selected_count': sum(pending(records[i], data_type, quality_level) for i in participants),
            'planned_delete_count': len(actions), 'retained_count': len(retained),
            'retained_ids': sorted(retained), 'ignored_relation_count': ignored,
            'relation_counts': dict(counts), 'skipped': skipped, 'actions': actions,
            'records': {i: records[i] for i in participants}}


def apply_cleanup(store, plan, *, task_id, journal, batch_size=200, dry_run=False, progress=None):
    deleted_ids = {item['id'] for item in plan['actions']}
    if deleted_ids.intersection(plan['retained_ids']):
        raise ValueError('retained knowledge cannot also be deleted')
    for item in plan['actions']:
        if item['retained_id'] not in plan['retained_ids']:
            raise ValueError('every deletion must reference a final survivor')
    for start in range(0, len(plan['actions']), batch_size):
        batch = plan['actions'][start:start + batch_size]
        results = ([{**item, 'status': 'planned'} for item in batch] if dry_run else
                   store.apply_batch(batch, plan['records'], task_id, journal))
        yield results
        if not dry_run:
            store.refresh()
        if progress:
            progress({'stage': 'applying', 'processed': start + len(batch)})
