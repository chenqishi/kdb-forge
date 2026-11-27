"""Run MySQL-configured nightly knowledge dedup tasks through the task service."""
import argparse
import json
import logging

from kdb.mining.tasks.submission.dedup_batch import load_schedules, run_schedules
from kdb.shared.config.paths import project_path
from kdb.shared.database.mysql import MySQLConnector


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mysql-config', default=str(project_path('config', 'mysql_conn_config.json')))
    parser.add_argument('--task-service-url', default='http://127.0.0.1:6000')
    parser.add_argument('--client', action='append', help='optional restriction; clients are configured in MySQL')
    parser.add_argument('--poll-interval', type=float, default=30)
    parser.add_argument('--poll-timeout', type=float, default=21600)
    parser.add_argument('--check', action='store_true', help='read and validate MySQL schedules; do not submit')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    try:
        if args.poll_interval <= 0 or args.poll_timeout <= 0:
            raise ValueError('poll interval and timeout must be positive')
        connector = MySQLConnector(args.mysql_config)
        plan = load_schedules(connector, args.client)
        if args.check:
            report = {'status': 'failed' if plan['errors'] else 'complete', 'check_only': True, **plan}
        else:
            report = run_schedules(connector, args.task_service_url, plan,
                poll_interval=args.poll_interval, poll_timeout=args.poll_timeout,
                emit=lambda event: logging.info('%s', json.dumps(event, ensure_ascii=False)))
    except Exception as exc:
        logging.exception('knowledge dedup schedule failed')
        report = {'status': 'failed', 'error': str(exc)}
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report['status'] == 'complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
