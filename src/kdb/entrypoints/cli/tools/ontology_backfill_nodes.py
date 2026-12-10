"""Backfill existing dops_ontology documents into dops_ontology_node with lossless round-trip verification."""
import argparse
import json
import sys

from kdb.retrieval.ontology.errors import OntologyError, ONTOLOGY_DB_UNAVAILABLE
from kdb.retrieval.ontology.node_repository import OntologyNodeRepository
from kdb.retrieval.ontology.repository import get_connector


def main(argv=None, repo=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Verify round-trip without writing to dops_ontology_node")
    parser.add_argument("--include-deleted", action="store_true", help="Also migrate soft-deleted legacy rows")
    parser.add_argument("--mysql-config", default=None, help="Optional explicit MySQL config JSON path")
    args = parser.parse_args(argv)
    try:
        if repo is None:
            connector = get_connector(args.mysql_config) if args.mysql_config else None
            repo = OntologyNodeRepository(connector)
        summary = repo.backfill_from_legacy(dry_run=args.dry_run, include_deleted=args.include_deleted)
        print(json.dumps({"success": True, **summary}, ensure_ascii=False))
        return 0
    except OntologyError as exc:
        print(json.dumps(exc.to_body(), ensure_ascii=False), file=sys.stderr)
        return 5 if exc.code == ONTOLOGY_DB_UNAVAILABLE else 4


if __name__ == "__main__":
    raise SystemExit(main())
