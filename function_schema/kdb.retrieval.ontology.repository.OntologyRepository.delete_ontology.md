# kdb.retrieval.ontology.repository.OntologyRepository.delete_ontology

## Signature

`OntologyRepository.delete_ontology(self, ontology_id: str, revision: Optional[int], app: Optional[str]=None) -> int`

## Inputs

ontology_id、可选revision、可选app（None表示不按app限制，传具体字符串时在UPDATE WHERE校验app匹配）；审核与启停状态不限制删除。

## Outputs

返回首次软删的实际行数，两个状态均保持不变。任意审核/生效状态都可软删；0由service区分已删、不存在/app不匹配和版本冲突。故障明确抛422/503/500。

## SQL

实际表：`dops_ontology`；DDL 来源：[建表](../migrations/20261117_ontology.sql)、[审核状态迁移](../migrations/20261118_ontology_review_status.sql)、[字段改名迁移](../migrations/20261118_ontology_status_rename.sql)与[APP作用域迁移](../migrations/20261206_ontology_app.sql)。仅 PRIMARY(id)、uk_ontology_id 唯一，不建业务唯一索引。

```sql
UPDATE dops_ontology SET del_flag=1,revision=revision+1,update_time=CURRENT_TIMESTAMP(3)
WHERE ontology_id=%s AND del_flag=0 [AND app=%s] [AND revision=%s];
```

参数ontology_id[,app][,revision]；只软删未删行，无revision时仍限制del_flag=0，提供app时避免误删其他APP行。返回rowcount；重复删除、不存在和app不匹配由service区分。

连接来自共享MySQLConnector；SET NAMES utf8mb4。写方法同一连接/游标显式REPEATABLE READ，成功commit、失败rollback；1213整笔重试一次；1205/连接断开503，3140/1406/1366映射422，其它500，响应不泄露堆栈。读路径不显式commit；游标/连接独立finally关闭，连接归还池。

## Source

`src/kdb/retrieval/ontology/repository.py`。设计依据：业务本体实现级设计说明书 v8；实现中的最小修正见 `docs/api.md` 的业务本体说明。
