"""Submit client-level dedup schedules stored in rf_app_offline_task."""
from collections import defaultdict
from datetime import datetime
import json
import time

import requests

from kdb.mining.tasks.dedup_dispatch import find_dedup_task
from kdb.mining.tasks.deduplication import DedupTaskOptions, normalize_task_info


def load_schedules(connector, clients=None):
    connection = connector.get_connection()
    if connection is None:
        raise RuntimeError('cannot load dedup schedules: MySQL unavailable')
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT id, client, user, item_key, item_value
            FROM rufitai.rf_app_offline_task
            WHERE task_type = %s AND IFNULL(del_flag, 0) = 0
              AND client IS NOT NULL AND TRIM(client) <> ''
              AND (user IS NULL OR TRIM(user) = '')
            ORDER BY id ASC
        """, ('knowledge_dedup',))
        rows = cursor.fetchall()
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()
    selected = set(clients) if clients is not None else None
    groups = defaultdict(dict)
    for row in rows:
        client = row['client'].strip()
        if selected is None or client in selected:
            groups[client][row['item_key']] = row['item_value']
    string_fields = {'index', 'data_type', 'quality_level', 'from_type', 'since', 'until',
                     'source_task_id', 'policy', 'config_path', 'search_config_path'}
    allowed = set(DedupTaskOptions.model_fields) - {'client', 'user'}
    tasks, errors, disabled = [], [], []
    for client, values in sorted(groups.items()):
        if str(values.get('enable', '0')).strip() != '1':
            disabled.append(client)
            continue
        try:
            options = {'client': client, 'policy': 'record_only',
                       'candidate_batch_size': 60, 'record_concurrency': 4}
            for key, value in values.items():
                if key == 'enable':
                    continue
                if key not in allowed:
                    raise ValueError('unknown dedup schedule parameter: ' + str(key))
                raw = str(value).strip() if value is not None else 'null'
                options[key] = raw if key in string_fields and raw != 'null' else json.loads(raw)
            tasks.append(normalize_task_info(options))
        except (ValueError, TypeError) as exc:
            errors.append({'client': client, 'error': str(exc)})
    scopes = defaultdict(list)
    for options in tasks:
        scopes[(options['index'], options['data_type'])].append(options['client'])
    unique = []
    for options in tasks:
        owners = scopes[(options['index'], options['data_type'])]
        if len(owners) == 1:
            unique.append(options)
        else:
            errors.append({'client': options['client'], 'error': 'multiple enabled clients configure '
                           + options['index'] + '/' + options['data_type'] + ': ' + ', '.join(owners)})
    return {'tasks': unique, 'errors': errors, 'disabled_clients': disabled}


def wait_for_task(api_base_url, task_id, *, poll_interval=30, poll_timeout=21600, session=requests):
    if poll_interval <= 0 or poll_timeout <= 0:
        raise ValueError('poll interval and timeout must be positive')
    deadline = time.monotonic() + poll_timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            response = session.get(api_base_url.rstrip('/') + '/task_info',
                                   params={'task_id': task_id}, timeout=10)
            response.raise_for_status()
            body = response.json()
            if body.get('code') != 0:
                raise ValueError('task status unavailable: ' + str(body.get('msg')))
            task = body['data']
            run_status = task.get('run_status')
            if run_status in (3, 1, -1):
                result = task.get('task_result') or {}
                result = json.loads(result) if isinstance(result, str) else result
                status = 'complete' if run_status == 3 and result.get('status') == 'complete' else 'failed'
                return {'task_id': task_id, 'status': status, 'run_status': run_status,
                        'task_result': result}
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            last_error = str(exc)
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(poll_interval, remaining))
    raise TimeoutError('task monitoring timed out; task remains owned by the service: '
                       + task_id + (('; ' + last_error) if last_error else ''))


def run_schedules(connector, api_base_url, plan, *, poll_interval=30, poll_timeout=21600,
                  session=requests, emit=None):
    report = {'status': 'failed' if plan['errors'] else 'complete', 'tasks': [],
              'configuration_errors': plan['errors'], 'disabled_clients': plan['disabled_clients']}
    for options in plan['tasks']:
        outcome = {'client': options['client'], 'index': options['index'],
                   'data_type': options['data_type'], 'policy': options['policy']}
        uncertain_submission = False
        try:
            active = find_dedup_task(connector, options)
            if active:
                outcome.update(task_id=active['task_id'], reused=True)
            else:
                started_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                uncertain_submission = True
                try:
                    response = session.post(api_base_url.rstrip('/') + '/start_task',
                        json={'task_type': 'knowledge_dedup', 'task_info': options}, timeout=90)
                    if response.status_code in (400, 422):
                        uncertain_submission = False
                        response.raise_for_status()
                    body = response.json()
                    if response.status_code not in (200, 409) or body.get('code') not in (0, 409):
                        raise ValueError('task submission not confirmed: ' + str(body.get('msg')))
                    task_id = body.get('data', {}).get('task_id')
                    if not task_id:
                        raise ValueError('task submission returned no task_id')
                    if (response.status_code == 409 and
                            body.get('data', {}).get('task_type', 'knowledge_dedup') != 'knowledge_dedup'):
                        uncertain_submission = False
                        outcome.update(task_id=task_id, status='busy',
                                       error='another knowledge maintenance task owns this scope')
                        report['status'] = 'failed'
                        report['tasks'].append(outcome)
                        if emit:
                            emit({'event': 'task_finished', **outcome})
                        continue
                    outcome.update(task_id=task_id, reused=response.status_code == 409)
                except (requests.RequestException, ValueError, KeyError, TypeError):
                    if not uncertain_submission:
                        raise
                    reconciled = find_dedup_task(connector, options, since=started_at)
                    if reconciled is None:
                        raise
                    outcome.update(task_id=reconciled['task_id'], reused=True,
                                   recovered_submission=True)
                uncertain_submission = False
            if emit:
                emit({'event': 'task_tracking', **outcome})
            outcome.update(wait_for_task(api_base_url, outcome['task_id'],
                poll_interval=poll_interval, poll_timeout=poll_timeout, session=session))
            if outcome['status'] != 'complete':
                report['status'] = 'failed'
        except Exception as exc:
            outcome.update(status='monitor_timeout' if isinstance(exc, TimeoutError) else
                           ('submission_unknown' if uncertain_submission else 'failed'), error=str(exc))
            report['status'] = 'failed'
        report['tasks'].append(outcome)
        if emit:
            emit({'event': 'task_finished', **outcome})
        if outcome['status'] in ('monitor_timeout', 'submission_unknown'):
            break
    return report
