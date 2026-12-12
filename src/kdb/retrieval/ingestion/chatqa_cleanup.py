"""Apply keep_preferred to the QA just ingested by one ChatQA task."""
from contextlib import closing, contextmanager
import fcntl
import json
from itertools import islice
from pathlib import Path

from kdb.retrieval.ingestion.conflict_store import fingerprint
from kdb.retrieval.ingestion.similarity_cleanup import apply_cleanup, pending, plan_cleanup


def batch_summary(index, task_id, dry_run=False):
    return dict(status='complete', cleanup_policy='keep_preferred', task_id=task_id,
                index=index, dry_run=dry_run, scanned_count=0, analyzed=0, reused=0,
                planned_delete_count=0, retained_count=0, deleted=0, previously_deleted=0, skipped=0, failed=0,
                skipped_relation_targets=0,
                relation_counts={}, usage={})


@contextmanager
def _retention_lock(output_dir, index, dry_run):
    if dry_run:
        yield
        return
    lock_dir = Path(output_dir).parent / '.chatqa_cleanup_locks'
    lock_dir.mkdir(parents=True, exist_ok=True)
    with (lock_dir / (index + '.lock')).open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _confirmed_prior_deletes(store, task_id, journal):
    if not journal.exists():
        return 0
    expected = {}
    with journal.open(encoding='utf-8') as handle:
        for line in handle:
            if not line.endswith('\n'):
                continue  # A truncated write-ahead entry precedes the corresponding ES request.
            item = json.loads(line)
            if item['task_id'] == task_id and item['index'] == store.index:
                expected[item['id']] = item['patch']['del_reason']
    ids = iter(expected)
    confirmed = 0
    while batch := list(islice(ids, 100)):
        confirmed += sum(row.get('del_flag') == 1 and row.get('del_reason') == expected[key]
                         for key, row in store.read_many(batch).items())
    return confirmed


def cleanup_chatqa_batch(store, task_id, make_job, output_dir, *, dry_run=False):
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError('an explicit ChatQA source task is required')
    summary = batch_summary(store.index, task_id, dry_run)
    journal = Path(output_dir) / 'similarity_cleanup_journal.jsonl'
    summary['previously_deleted'] = _confirmed_prior_deletes(store, task_id, journal)
    if not dry_run:
        # One visibility barrier after the upload lets records from the same batch find each other.
        store.refresh()
    selected = {}
    unchecked = []
    preview = {}

    def collect(result):
        row = result['current']
        if result['status'] == 'complete' and dry_run:
            preview[row['_id']] = row['similarity_info']
        elif result['status'] == 'failed':
            summary.setdefault('first_failure', {'id': row['_id'], 'errors': result.get('errors', [])[:1]})

    with closing(store.scan_pending('qa', 'high', 100, chatqa_task_id=task_id)) as rows:
        for row in rows:
            if (row['_index'] != store.index or row.get('task_id') != task_id
                    or row.get('from_type') != 'chat_auto' or not pending(row, 'qa', 'high')):
                raise ValueError('ChatQA selection returned an out-of-scope record')
            signature = fingerprint(row)
            selected[row['_id']] = signature
            marker = row.get('dedup_check') or {}
            if marker.get('status') == 'complete' and marker.get('fingerprint') == signature:
                summary['reused'] += 1
            else:
                unchecked.append(row['_id'])
    summary['scanned_count'] = len(selected)
    # Close the ES scroll before any potentially long model requests.
    if unchecked:
        job = make_job()
        ids = iter(unchecked)
        while batch := list(islice(ids, 100)):
            rows = store.read_many(batch)
            current = [row for row in rows.values() if pending(row, 'qa', 'high')
                       and row.get('from_type') == 'chat_auto' and fingerprint(row) == selected[row['_id']]]
            summary['skipped'] += len(batch) - len(current)
            if current:
                report = job.run(current, policy='record_only', record_concurrency=4, dry_run=dry_run,
                                 max_records=len(current), sink=collect)
                summary['analyzed'] += report['processed']
                summary['failed'] += report['failed'] + report['needs_recheck']
                summary['skipped'] += report['skipped']
                summary['usage'] = report['usage']
    if summary['failed'] or summary['skipped']:
        summary['status'] = 'failed' if summary['failed'] else 'partial'
        return summary
    if not selected:
        return summary

    def source_rows():
        ids = iter(selected)
        while batch := list(islice(ids, 100)):
            rows = store.read_many(batch)
            for identifier in batch:
                row = rows.get(identifier)
                if not row or not pending(row, 'qa', 'high'):
                    continue  # Already cleaned or reviewed concurrently.
                signature = selected[identifier]
                marker = row.get('dedup_check') or {}
                if (row.get('task_id') != task_id or row.get('from_type') != 'chat_auto'
                        or fingerprint(row) != signature):
                    raise RuntimeError('ChatQA source changed before cleanup: ' + identifier)
                if identifier in preview:
                    row['similarity_info'] = preview[identifier]
                    row['dedup_check'] = {'status': 'complete', 'fingerprint': signature}
                elif marker.get('status') != 'complete' or marker.get('fingerprint') != signature:
                    raise RuntimeError('ChatQA check is no longer current: ' + identifier)
                yield row

    # Concurrent mining tasks can recall the same peer. Re-read and choose survivors under one index lock.
    with _retention_lock(output_dir, store.index, dry_run):
        plan = plan_cleanup(store, source_rows=source_rows())
        for key in ('planned_delete_count', 'retained_count', 'relation_counts'):
            summary[key] = plan[key]
        summary['skipped_relation_targets'] = len(plan['skipped'])
        for batch in apply_cleanup(store, plan, task_id=task_id, journal=journal, dry_run=dry_run):
            for action in batch:
                if action['status'] != 'planned':
                    summary[action['status']] += 1
    if summary['failed'] or summary['skipped']:
        summary['status'] = 'failed' if summary['failed'] else 'partial'
    return summary
