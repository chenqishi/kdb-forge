# kdb.retrieval.ontology.repository.OntologyRepository.insert_ontology

## Signature

`OntologyRepository.insert_ontology(self, vd: ValidatedDocument, status: str, audit_status: str=DEFAULT_AUDIT_STATUS, app: str='') -> str`

## Inputs

ValidatedDocument、status（active/inactive）、audit_status（pending/approved/rejected，默认pending）、app（可选应用ID字符串，默认空串）；UUID4 hex由仓储生成。

## Outputs

返回生成的ontology_id；app与两个状态同时落库，audit_status默认pending。所有未删行按(client,product,app,name)占业务键，冲突409含已有ID、两个状态及revision；业务状态、app格式及client非空约束由service校验。故障明确抛422/503/500。

## SQL

实际表：`dops_ontology`；DDL 来源：[建表](../migrations/20261117_ontology.sql)、[审核状态迁移](../migrations/20261118_ontology_review_status.sql)、[字段改名迁移](../migrations/20261118_ontology_status_rename.sql)与[APP作用域迁移](../migrations/20261206_ontology_app.sql)。仅 PRIMARY(id)、uk_ontology_id 唯一，不建业务唯一索引。

```sql
SELECT ontology_id,status,audit_status,revision FROM dops_ontology
WHERE client=%s AND product=%s AND app=%s AND name=%s AND del_flag=0 FOR UPDATE;
INSERT INTO dops_ontology
(ontology_id,client,product,app,name,alias_name,description,data_json,status,audit_status)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s);
```

判重参数 client,product,app,name；插入参数 UUID4 hex,client,product,app,name,alias JSON,description,document JSON,status,audit_status。同一事务/游标；命中未删行抛409，details含已有id/status/audit_status/revision。1062仅可能ontology_id冲突，重生UUID重试一次；成功返回生成id。

连接来自共享MySQLConnector；SET NAMES utf8mb4。写方法同一连接/游标显式REPEATABLE READ，成功commit、失败rollback；1213整笔重试一次；1205/连接断开503，3140/1406/1366映射422，其它500，响应不泄露堆栈。读路径不显式commit；游标/连接独立finally关闭，连接归还池。

## Source

`src/kdb/retrieval/ontology/repository.py`。设计依据：业务本体实现级设计说明书 v8；实现中的最小修正见 `docs/api.md` 的业务本体说明。
