"""Backfill existing dops_ontology documents into dops_ontology_node and persisted node embeddings."""
import argparse
import json
import os
from pathlib import Path
import sys

from kdb.retrieval.ontology.errors import OntologyError, ONTOLOGY_DB_UNAVAILABLE
from kdb.retrieval.ontology.node_repository import EMBEDDING_BATCH_SIZE, OntologyNodeRepository
from kdb.retrieval.ontology.repository import get_connector


def _load_embedder(config_path=None):
    from kdb.shared.clients.embedding_tools import AliEmbedding
    resolved = config_path or os.environ.get("KDB_EMBEDDING_CONFIG")
    if not resolved:
        root = Path(__file__).resolve().parents[5]
        for candidate in (
            root / "private/services/retrieval/config_ali_embedding.json",
            root / "config/config_ali_embedding.json",
        ):
            if candidate.exists():
                resolved = str(candidate)
                break
    if not resolved:
        raise FileNotFoundError("未找到 AliEmbedding 配置文件，请通过 --embedding-config 或 KDB_EMBEDDING_CONFIG 指定")
    return AliEmbedding(resolved)


def main(argv=None, repo=None, embedder=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Preview without writing to dops_ontology_node")
    parser.add_argument("--include-deleted", action="store_true", help="Also migrate soft-deleted legacy rows")
    parser.add_argument("--mysql-config", default=None, help="Optional explicit MySQL config JSON path")
    parser.add_argument("--backfill-embeddings", action="store_true",
                        help="Backfill persisted L2-normalized float32 embeddings in <=10 batches")
    parser.add_argument("--embedding-config", default=None, help="Optional explicit AliEmbedding config JSON path")
    parser.add_argument("--batch-size", type=int, default=EMBEDDING_BATCH_SIZE,
                        help="Embedding batch size (capped at 10 for DashScope)")
    parser.add_argument("--force", action="store_true", help="Recompute embeddings even when content_hash matches")
    args = parser.parse_args(argv)
    try:
        active_embedder = embedder
        if args.backfill_embeddings and active_embedder is None and (repo is None or getattr(repo, "_embedder", None) is None):
            active_embedder = _load_embedder(args.embedding_config)
        if repo is None:
            connector = get_connector(args.mysql_config) if args.mysql_config else None
            repo = OntologyNodeRepository(connector, embedder=active_embedder)
        elif active_embedder is not None and getattr(repo, "_embedder", None) is None:
            repo._embedder = active_embedder
        if args.backfill_embeddings:
            summary = repo.backfill_embeddings(batch_size=args.batch_size, dry_run=args.dry_run, force=args.force)
        else:
            summary = repo.backfill_from_legacy(dry_run=args.dry_run, include_deleted=args.include_deleted)
        print(json.dumps({"success": True, **summary}, ensure_ascii=False))
        return 0
    except OntologyError as exc:
        print(json.dumps(exc.to_body(), ensure_ascii=False), file=sys.stderr)
        return 5 if exc.code == ONTOLOGY_DB_UNAVAILABLE else 4


if __name__ == "__main__":
    raise SystemExit(main())
