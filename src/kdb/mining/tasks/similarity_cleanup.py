"""Task controller for resolving already recorded relationships in pending knowledge."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import tempfile
import time
from typing import Optional

from kdb.mining.bridges.retrieval import (
    apply_similarity_cleanup, build_similarity_cleanup_store, plan_similarity_cleanup,
)
from kdb.mining.tasks.deduplication import _publish, _resource_usage
from kdb.mining.tasks.status import TaskStatusUpdater
from kdb.shared.config.knowledge_cleanup import CleanupScope
from kdb.shared.config.paths import project_path

TASK_TYPE = 'knowledge_similarity_cleanup'


class CleanupTaskOptions(CleanupScope):
    search_config_path: Optional[str] = None


def normalize_task_info(task_info):
    return CleanupTaskOptions.model_validate(task_info).model_dump()


def plan_summary(plan):
    summary = {key: value for key, value in plan.items()
               if key not in {'records', 'actions', 'skipped', 'retained_ids'}}
    summary.update(ignored_reference_count=len(plan['skipped']),
                   preview=plan['actions'][:100], preview_truncated=len(plan['actions']) > 100,
                   retained_ids=plan['retained_ids'][:100],
                   retained_ids_truncated=len(plan['retained_ids']) > 100,
                   ignored_reference_examples=plan['skipped'][:20])
    return summary


def estimate_task(task_info, script_dir=None):
    options = normalize_task_info(task_info)
    root = Path(script_dir or project_path())
    store = build_similarity_cleanup_store(options['index'], str(root / (
        options['search_config_path'] or 'config/config_for_search_index.json')))
    try:
        plan = plan_similarity_cleanup(store, data_type=options['data_type'],
            quality_level=options['quality_level'], relations=options['relations'], batch_size=options['batch_size'])
        return {'task_type': TASK_TYPE, 'parameters': options, **plan_summary(plan),
                'estimate': {'estimated': True, 'total_tokens': 0, 'llm_calls': 0}}
    finally:
        store.close()


def run_task(script_dir, task_id, task_info):
    if not isinstance(task_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', task_id):
        raise ValueError('invalid task_id')
    options = normalize_task_info(task_info)
    root = Path(script_dir)
    task_root = root / 'private' / 'similarity_cleanup' / 'tasks' / task_id
    task_root.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix='run-', dir=task_root))
    summary = {'task_type': TASK_TYPE, 'task_id': task_id, 'status': 'running',
        'parameters': options, 'client': options['client'], 'index': options['index'],
        'processed': 0, 'deleted': 0, 'failed': 0, 'skipped': 0, 'results': [],
        'usage': {kind: {'calls': 0, 'total_tokens': 0} for kind in ('llm', 'rerank', 'embedding')},
        'artifacts': {name: str(output / filename) for name, filename in
            (('plan', 'plan.json'), ('results', 'results.jsonl'), ('journal', 'journal.jsonl'),
             ('summary', 'summary.json'))}}
    updater, store = None, None
    started, cpu_started = time.perf_counter(), time.process_time()
    next_publish = time.monotonic() + 30

    def publish(report=None, *, force=False, run_status=None):
        nonlocal next_publish
        summary.update(report or {})
        summary['last_activity_at'] = datetime.now(timezone.utc).isoformat()
        now = time.monotonic()
        if force or now >= next_publish:
            checkpoint = output / 'summary.tmp'
            checkpoint.write_text(json.dumps(summary, ensure_ascii=False), encoding='utf-8')
            checkpoint.replace(output / 'summary.json')
            _publish(updater, task_id, summary, summary.get('stage', '相似知识整理'), run_status)
            next_publish = now + 30

    try:
        updater = TaskStatusUpdater(str(root / 'config/mysql_conn_config.json'))
        publish({'stage': '选取待审核相似知识'}, force=True, run_status=2)
        store = build_similarity_cleanup_store(options['index'], str(root / (
            options['search_config_path'] or 'config/config_for_search_index.json')))
        plan = plan_similarity_cleanup(store, data_type=options['data_type'],
            quality_level=options['quality_level'], relations=options['relations'],
            batch_size=options['batch_size'], progress=publish)
        with (output / 'plan.json').open('w', encoding='utf-8') as handle:
            json.dump(plan, handle, ensure_ascii=False)
        publish({**plan_summary(plan), 'stage': '执行相似知识整理'}, force=True)
        with (output / 'results.jsonl').open('w', encoding='utf-8') as handle:
            for batch in apply_similarity_cleanup(store, plan, task_id=task_id,
                    journal=summary['artifacts']['journal'], batch_size=options['batch_size'],
                    dry_run=options['dry_run'], progress=publish):
                for result in batch:
                    summary['processed'] += 1
                    if result['status'] in ('deleted', 'failed', 'skipped'):
                        summary[result['status']] += 1
                    if len(summary['results']) < 100:
                        summary['results'].append(result)
                handle.writelines(json.dumps(result, ensure_ascii=False) + '\n' for result in batch)
                handle.flush()
                publish()
        summary['results_truncated'] = summary['processed'] > len(summary['results'])
        summary['status'] = 'failed' if summary['failed'] else 'partial' if summary['skipped'] else 'complete'
        summary['performance'] = _resource_usage(started, cpu_started)
        publish({'stage': '相似知识整理' + ('完成' if summary['status'] == 'complete' else '未完全完成')},
                force=True, run_status=3 if summary['status'] == 'complete' else 1)
    except Exception as exc:
        summary.update(status='failed', error=str(exc), performance=_resource_usage(started, cpu_started))
        if updater is not None:
            try:
                publish({'stage': '相似知识整理失败'}, force=True, run_status=1)
            except Exception as status_error:
                summary['status_error'] = str(status_error)
    finally:
        summary['results_truncated'] = summary['processed'] > len(summary['results'])
        try:
            if store is not None:
                store.close()
        finally:
            (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary
