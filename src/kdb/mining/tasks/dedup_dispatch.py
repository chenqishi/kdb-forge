"""Index-scoped admission and recovery queries for the existing task service."""
from contextlib import contextmanager
import json

import kdb.mining.tasks.state as runtime_state

KNOWLEDGE_TASK_TYPES = ('knowledge_dedup', 'knowledge_similarity_cleanup')


def find_dedup_task(connector, task_info, *, since=None, exclude_task_id=None,
                    task_types=('knowledge_dedup',)):
    connection = connector.get_connection()
    if connection is None:
        raise RuntimeError('cannot query knowledge dedup tasks: MySQL unavailable')
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        active = 'run_status IN (0, 2, 4)'
        conditions = ['task_type IN (' + ', '.join(['%s'] * len(task_types)) + ')']
        values = list(task_types)
        if since is None:
            conditions.append(active)
        else:
            conditions.append('(' + active + ' OR create_time >= %s)')
            values.append(since)
        if exclude_task_id is not None:
            conditions.append('task_id <> %s')
            values.append(exclude_task_id)
        cursor.execute(
            'SELECT task_id, task_type, task_info, run_status, create_time '
            'FROM rufitai.dops_task_kggen_info WHERE ' + ' AND '.join(conditions)
            + ' ORDER BY (' + active + ') DESC, create_time DESC', tuple(values))
        scope = (task_info.get('index') or task_info['client'], task_info.get('data_type', 'qa'))
        for row in cursor.fetchall():
            saved = row['task_info']
            saved = json.loads(saved) if isinstance(saved, str) else saved
            if (saved.get('index') or saved.get('client'), saved.get('data_type', 'qa')) == scope:
                return row
        return None
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


@contextmanager
def dedup_submission_guard(task_type, task_info, *, exclude_task_id=None):
    if task_type not in KNOWLEDGE_TASK_TYPES:
        yield None
        return
    with runtime_state.dedup_submission_lock:
        yield find_dedup_task(runtime_state.mysql_connector, task_info,
                              exclude_task_id=exclude_task_id, task_types=KNOWLEDGE_TASK_TYPES)
