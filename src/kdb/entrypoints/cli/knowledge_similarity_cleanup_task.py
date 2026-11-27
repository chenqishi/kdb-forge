"""Task-service entrypoint for pending knowledge similarity cleanup."""
import argparse
import json
import logging

from kdb.mining.tasks.similarity_cleanup import run_task


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--script-dir', required=True)
    parser.add_argument('--task-id', required=True)
    parser.add_argument('--task-info', required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    try:
        summary = run_task(args.script_dir, args.task_id, json.loads(args.task_info))
    except Exception as exc:
        logging.exception('knowledge similarity cleanup failed')
        print(json.dumps({'status': 'failed', 'error': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary['status'] == 'complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
