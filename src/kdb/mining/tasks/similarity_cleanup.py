"""Task controller for resolving already recorded relationships in pending knowledge."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import tempfile
import time
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from kdb.mining.bridges.retrieval import (
    apply_similarity_cleanup, build_similarity_cleanup_store, plan_similarity_cleanup,
)
from kdb.mining.tasks.deduplication import _publish, _resource_usage
from kdb.mining.tasks.status import TaskStatusUpdater
from kdb.shared.config.paths import project_path

TASK_TYPE = 'knowledge_similarity_cleanup'


class CleanupTaskOptions(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

    client: str = Field(min_length=1, max_length=255)
    user: Optional[str] = None
    index: Optional[str] = None
    data_type: Literal['qa', 'segment'] = 'qa'
    quality_level: Optional[Literal['high', 'mid', 'low']] = 'high'
    relations: list[Literal['duplicate', 'overlap', 'conflict']] = Field(
        default_factory=lambda: ['duplicate', 'overlap', 'conflict'], min_length=1, max_length=3)
    keep_rule: Literal['approved_then_newest'] = 'approved_then_newest'
    dry_run: bool = False
    batch_size: int = Field(default=200, ge=1, le=500)
    search_config_path: Optional[str] = None


def normalize_task_info(task_info):
    options = CleanupTaskOptions.model_validate(task_info).model_dump()
    options['index'] = options['index'] if options['index'] is not None else options['client']
    for key in ('client', 'index'):
        if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]*', options[key]):
            raise ValueError(key + ' must identify one index; wildcards and lists are forbidden')
    if len(set(options['relations'])) != len(options['relations']):
        raise ValueError('relations must not contain duplicate values')
    return options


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
                    handle.write(json.dumps(result, ensure_ascii=False) + '\n')
                    summary['processed'] += 1
                    if result['status'] in ('deleted', 'failed', 'skipped'):
                        summary[result['status']] += 1
                    if len(summary['results']) < 100:
                        summary['results'].append(result)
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
        (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
        if store is not None:
            store.close()
    return summary
