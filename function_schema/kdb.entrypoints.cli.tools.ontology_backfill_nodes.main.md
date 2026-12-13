# kdb.entrypoints.cli.tools.ontology_backfill_nodes.main

## Signature

`main(argv=None, repo=None, embedder=None) -> int`

## Inputs

- CLI 参数：`--dry-run`、`--include-deleted`、`--mysql-config <path>`、`--backfill-embeddings`、`--embedding-config <path>`、`--batch-size <= 10`、`--force`；可选注入 `repo`/`embedder`。

## Outputs

- 将结果 JSON 输出至 stdout，退出码 `0` 成功、`4` 校验/业务错误、`5` 数据库不可用。

## SQL

经 `OntologyNodeRepository.backfill_from_legacy` 只读查询 `dops_ontology`，幂等写入 `dops_ontology_node`，不修改 `dops_ontology` 任何行。

## Source

`src/kdb/entrypoints/cli/tools/ontology_backfill_nodes.py`
