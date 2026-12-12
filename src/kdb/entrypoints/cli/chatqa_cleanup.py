"""Finish the current ChatQA upload before the mining task reports success."""
import argparse
from contextlib import ExitStack
import json
import logging
import os
from pathlib import Path

from kdb.retrieval.ingestion.chatqa_cleanup import batch_summary, cleanup_chatqa_batch
from kdb.retrieval.ingestion.conflict_runtime import build_job
from kdb.retrieval.ingestion.similarity_cleanup_store import build_store
from kdb.shared.config.paths import project_path


def finish_upload(result_file, index, task_id):
    path = Path(result_file)
    with path.open(encoding='utf-8') as handle:
        receipt = json.load(handle)
    if (not receipt.get('upload_complete') or receipt.get('chatqa_task_id') != task_id
            or not task_id or receipt.get('index') != index):
        raise ValueError('cleanup requires the completed upload receipt for this task and index')
    if (receipt.get('similarity_cleanup') or {}).get('status') == 'complete':
        return True
    try:
        with ExitStack() as stack:
            search_config = receipt['search_config']
            def make_job():
                job = build_job(index, search_config_path=search_config,
                                config_path=os.getenv('KDB_DEDUP_CONFIG') or project_path('config', 'knowledge_dedup.json'),
                                journal=path.parent / 'similarity_check_journal.jsonl')
                stack.callback(job.store.interface.engine.close)
                return job

            summary = batch_summary(index, task_id)
            if receipt['insert_success_num']:
                store = build_store(index, search_config)
                stack.callback(store.close)
                summary = cleanup_chatqa_batch(store, task_id, make_job, path.parent)
    except Exception as exc:
        logging.exception('ChatQA similarity cleanup failed')
        summary = {'status': 'failed', 'cleanup_policy': 'keep_preferred', 'task_id': task_id,
                   'index': index, 'error': str(exc)}
    receipt['similarity_cleanup'] = summary
    tmp = path.with_suffix('.tmp')
    with tmp.open('w', encoding='utf-8') as handle:
        json.dump(receipt, handle, ensure_ascii=False)
    tmp.replace(path)
    return summary['status'] == 'complete'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result-file', required=True)
    parser.add_argument('--index', required=True)
    parser.add_argument('--task-id', required=True)
    args = parser.parse_args()
    raise SystemExit(0 if finish_upload(args.result_file, args.index, args.task_id) else 1)
