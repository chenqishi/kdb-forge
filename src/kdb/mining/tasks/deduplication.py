"""Run incremental knowledge deduplication through the existing task service."""
import copy
import json
import os
import re
import resource
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from kdb.mining.bridges.retrieval import build_dedup_job, estimate_dedup_tokens
from kdb.mining.tasks.status import TaskStatusUpdater
from kdb.shared.config.paths import project_path


class DedupTaskOptions(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

    client: str = Field(min_length=1, max_length=255)
    user: Optional[str] = None
    index: Optional[str] = None
    data_type: Literal['qa', 'segment'] = 'qa'
    unaudited: bool = True
    quality_level: Optional[Literal['high', 'mid', 'low']] = 'high'
    from_type: Optional[str] = Field(default='chatqa', min_length=1)
    only_unchecked: bool = True
    since: Optional[str] = None
    until: Optional[str] = None
    source_task_id: Optional[str] = None
    policy: Literal['record_only', 'keep_old', 'keep_new'] = 'keep_old'
    dry_run: bool = False
    estimate_only: bool = False
    max_records: Optional[int] = Field(default=None, ge=1)
    batch_size: int = Field(default=100, ge=1, le=500)
    candidate_batch_size: int = Field(default=20, ge=1, le=60)
    record_concurrency: int = Field(default=4, ge=1, le=4)
    limit: int = Field(default=60, ge=1, le=60)
    threshold: float = Field(default=0.1, ge=0, le=1, allow_inf_nan=False)
    min_shared_topics: int = Field(default=1, ge=0, le=2)
    config_path: Optional[str] = None
    search_config_path: Optional[str] = None


def normalize_task_info(task_info):
    options = DedupTaskOptions.model_validate(task_info).model_dump()
    options['index'] = options['index'] if options['index'] is not None else options['client']
    for key in ('client', 'index'):
        if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]*', options[key]):
            raise ValueError(key + ' must identify one index; wildcards and lists are forbidden')
    if options['from_type'] == 'chatqa':
        options['from_type'] = 'chat_auto'
    if options['from_type'] is not None and not options['from_type'].strip():
        raise ValueError('from_type must be nonempty or null')
    times = {}
    for key in ('since', 'until'):
        if options[key] is not None:
            value = datetime.fromisoformat(options[key].replace('Z', '+00:00'))
            times[key] = value if value.tzinfo else value.replace(tzinfo=ZoneInfo('Asia/Shanghai'))
    if len(times) == 2 and times['since'] > times['until']:
        raise ValueError('since must not be later than until')
    return options


def _job_for_task(options, script_dir, journal=None):
    root = Path(script_dir)
    config = options['config_path'] or os.environ.get('KDB_DEDUP_CONFIG') or 'config/knowledge_dedup.json'
    config = Path(config)
    search = Path(options['search_config_path']) if options['search_config_path'] else None
    job = build_dedup_job(options['index'], config_path=str(config if config.is_absolute() else root / config),
        search_config_path=str(search if search.is_absolute() else root / search) if search else None,
        journal=journal)
    job.limit = options['limit']
    job.threshold = options['threshold']
    job.min_shared_topics = options['min_shared_topics']
    if hasattr(job.models, 'config'):
        job.models.config.setdefault('llm', {})['candidate_batch_size'] = options['candidate_batch_size']
    return job


def _selection_record(record):
    return {key: record[key] for key in ('_id', '_index', 'data_type', 'title', 'content', 'keywords',
        'ext_info', 'task_id', 'audit_result', 'del_flag', 'insert_time', 'quality_level', 'from_type',
        'from_type_norm', 'dedup_check', 'similarity_info', 'simility_info') if key in record}


def select_and_estimate(job, options, emit=None):
    rows = job.store.scan(options['data_type'], since=options['since'], until=options['until'],
        unaudited=options['unaudited'], task_id=options['source_task_id'], only_unchecked=options['only_unchecked'],
        quality_level=options['quality_level'], from_type=options['from_type'],
        missing_similarity_info=options['only_unchecked'])
    result = {'selected_count': 0, 'selection_truncated': False,
              'estimate': {'estimated': True, 'input_tokens': 0, 'output_tokens': 0, 'total_tokens': 0,
                           'embedding_tokens': None, 'candidate_count': job.limit}}
    try:
        for row in rows:
            if options['max_records'] is not None and result['selected_count'] >= options['max_records']:
                result['selection_truncated'] = True
                break
            estimate = estimate_dedup_tokens(row, job.limit,
                {**(getattr(job.models, 'config', {}).get('llm') or {}),
                 'candidate_batch_size': options['candidate_batch_size']})
            result['selected_count'] += 1
            for key in ('input_tokens', 'output_tokens'):
                result['estimate'][key] += estimate[key]
            result['estimate']['assumption'] = estimate['assumption']
            if emit:
                emit(_selection_record(row))
    finally:
        if hasattr(rows, 'close'):
            rows.close()
    result['estimate']['total_tokens'] = result['estimate']['input_tokens'] + result['estimate']['output_tokens']
    return result


def estimate_task(task_info, script_dir=None):
    options = normalize_task_info(task_info)
    job = _job_for_task(options, script_dir or project_path())
    return {'task_type': 'knowledge_dedup', 'index': options['index'], 'parameters': options,
            **select_and_estimate(job, options)}


def _record_batches(path, batch_size):
    with path.open(encoding='utf-8') as handle:
        batch = []
        while True:
            line = handle.readline(2 * 1024 * 1024 + 1)
            if not line:
                break
            if len(line) > 2 * 1024 * 1024:
                raise ValueError('selection record exceeds 2 MiB')
            batch.append(json.loads(line))
            if len(batch) == batch_size:
                yield batch
                batch = []
        if batch:
            yield batch


def _write_result(handle, result, summary):
    compact = {key: value for key, value in result.items() if key not in {'current', 'candidates'}}
    compact['current'] = _selection_record(result['current'])
    compact['candidate_ids'] = [row['_id'] for row in result.get('candidates', [])]
    handle.write(json.dumps(compact, ensure_ascii=False) + '\n')
    handle.flush()
    summary['actions'].update(action['action'] for action in result.get('actions', []))
    summary['relations'].update(relation['relation'] for relation in result.get('similarity_info', []))


def _publish(updater, task_id, summary, stage, run_status=None):
    if not updater.update_task_result(task_id, json.dumps(summary, ensure_ascii=False)):
        raise RuntimeError('failed to persist dedup task result')
    saved = (updater.update_task_stage(task_id, stage) if run_status is None
             else updater.update_task_run_status(task_id, run_status, stage))
    if not saved:
        raise RuntimeError('failed to persist dedup task status')


def _resource_usage(started, cpu_started):
    elapsed = time.perf_counter() - started
    cpu = time.process_time() - cpu_started
    return {'wall_seconds': elapsed, 'cpu_seconds': cpu,
            'average_cpu_cores': cpu / elapsed if elapsed else 0,
            'peak_rss_mb': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024}


def run_task(script_dir, task_id, task_info):
    started, cpu_started = time.perf_counter(), time.process_time()
    if not isinstance(task_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', task_id):
        raise ValueError('invalid task_id')
    root = Path(script_dir)
    task_root = root / 'private' / 'dedup' / 'tasks' / task_id
    task_root.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix='run-', dir=task_root))
    selection, results = output / 'selection.jsonl', output / 'results.jsonl'
    summary = {'task_type': 'knowledge_dedup', 'task_id': task_id, 'status': 'running',
               'processed': 0, 'failed': 0, 'skipped': 0, 'needs_recheck': 0,
               'analysis_rechecks': 0,
               'actions': Counter(), 'relations': Counter(),
               'artifacts': {'selection': str(selection), 'results': str(results),
                             'summary': str(output / 'summary.json'), 'journal': str(task_root / 'journal.jsonl')}}
    updater = None
    job = None
    try:
        options = normalize_task_info(task_info)
        summary.update(parameters=options, index=options['index'], client=options['client'])
        updater = TaskStatusUpdater(str(root / 'config' / 'mysql_conn_config.json'))
        _publish(updater, task_id, summary, '选取知识并估算Token', 2)
        job = _job_for_task(options, root, summary['artifacts']['journal'])
        with selection.open('w', encoding='utf-8') as handle:
            summary.update(select_and_estimate(job, options,
                lambda row: handle.write(json.dumps(row, ensure_ascii=False) + '\n')))
        _publish(updater, task_id, summary, '已选取 ' + str(summary['selected_count']) + ' 条知识')
        next_publish = time.monotonic() + 30

        def publish_progress(report):
            nonlocal next_publish
            for key in ('processed', 'failed', 'skipped', 'needs_recheck'):
                summary[key] = baseline[key] + report[key]
            now = time.monotonic()
            if now < next_publish:
                return
            summary['usage'] = copy.deepcopy(job.models.usage)
            summary['usage']['embedding'] = {'total_tokens': None, 'note': 'existing embedding interface does not return usage'}
            _publish(updater, task_id, summary,
                     f"去重处理 {summary['processed'] + summary['skipped']}/{summary['selected_count']}")
            next_publish = now + 30

        with results.open('w', encoding='utf-8') as handle:
            if not options['estimate_only']:
                for batch in _record_batches(selection, options['batch_size']):
                    baseline = {key: summary[key] for key in ('processed', 'failed', 'skipped', 'needs_recheck')}
                    report = job.run(batch, policy=options['policy'], dry_run=options['dry_run'],
                        max_records=options['batch_size'], current_only=options['policy'] == 'keep_old',
                        record_concurrency=options['record_concurrency'],
                        sink=lambda row: _write_result(handle, row, summary), progress=publish_progress)
                    for key in ('processed', 'failed', 'skipped', 'needs_recheck'):
                        summary[key] = baseline[key] + report[key]
                    summary['usage'] = report['usage']
                    summary['record_concurrency'] = report['record_concurrency']
                    summary['analysis_rechecks'] += report['analysis_rechecks']
        summary.setdefault('usage', {'llm': {}, 'rerank': {}, 'embedding': {'total_tokens': 0}})
        summary['status'] = 'failed' if summary['failed'] else 'partial' if summary['needs_recheck'] else 'complete'
        summary['performance'] = _resource_usage(started, cpu_started)
        _publish(updater, task_id, summary, '去重任务' + ('完成' if summary['status'] == 'complete' else '未完全完成'),
                 3 if summary['status'] == 'complete' else 1)
    except Exception as exc:
        summary.update(status='failed', error=str(exc))
        summary['performance'] = _resource_usage(started, cpu_started)
        if job is not None:
            summary['usage'] = copy.deepcopy(job.models.usage)
            summary['usage']['embedding'] = {'total_tokens': None, 'note': 'existing embedding interface does not return usage'}
        if updater is not None:
            try:
                _publish(updater, task_id, summary, '去重任务失败', 1)
            except Exception as status_error:
                summary['status_error'] = str(status_error)
    finally:
        (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary
