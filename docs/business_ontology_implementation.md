# 业务本体实现说明

本页按已落地源码说明业务本体的处理过程、数据约束和模块位置。实现基于重构后的代码，当前接口、函数命名及行为以 `main` 分支为准。请求和响应字段详见 [API 文档](api.md#业务本体)。

## 代码组成与调用关系

HTTP 请求由现有检索应用接收，依次经过请求模型、路由、业务服务和存储层。创建及包含正文的更新在进入写事务前执行文档校验；统一更新入口也支持仅改启停/审核状态。存储层复用共享 `MySQLConnector`；元信息接口直接返回常量，不连接数据库。

| 位置 | 已实现职责 |
|---|---|
| [ontology_routes.py](../src/kdb/entrypoints/http/retrieval/ontology_routes.py) / [ontology_models.py](../src/kdb/entrypoints/http/retrieval/ontology_models.py) | 注册 8 个既有整篇接口 + 6 个细粒度节点接口，检查请求参数，定义响应模型及错误处理 |
| [service.py](../src/kdb/retrieval/ontology/service.py) / [node_service.py](../src/kdb/retrieval/ontology/node_service.py) | 整篇接口写路径收拢至节点真值源；新增单节点增改、逐条/批量审核、列表与检索服务 |
| [validation.py](../src/kdb/retrieval/ontology/validation.py) / [models.py](../src/kdb/retrieval/ontology/models.py) / [nodes.py](../src/kdb/retrieval/ontology/nodes.py) | 整篇与单节点校验、整篇拆解、跨引用检查、旧表汇总聚合及节点混合检索排序 |
| [node_repository.py](../src/kdb/retrieval/ontology/node_repository.py) / [repository.py](../src/kdb/retrieval/ontology/repository.py) | `dops_ontology_node` 唯一写真值源、同事务旧表汇总同步、逐条审核与作用域节点查询；兼容旧表只读查询 |
| [schema.py](../src/kdb/retrieval/ontology/schema.py) / [ontology.schema.json](../src/kdb/retrieval/ontology/ontology.schema.json) | 共享枚举（含 `NODE_TYPES` / `USAGE_VALUES`）和限制；从 Pydantic 模型生成、核对 JSON Schema |
| [ontology_clone.py](../src/kdb/entrypoints/cli/tools/ontology_clone.py) / [ontology_backfill_nodes.py](../src/kdb/entrypoints/cli/tools/ontology_backfill_nodes.py) | 模板克隆 CLI 与存量 `dops_ontology` → `dops_ontology_node` 无损幂等回填 CLI |
| [建表](../migrations/20261117_ontology.sql) / [审核字段迁移](../migrations/20261118_ontology_review_status.sql) / [字段改名](../migrations/20261118_ontology_status_rename.sql) / [APP 作用域迁移](../migrations/20261206_ontology_app.sql) / [节点主表迁移](../migrations/20261210_ontology_node.sql) / [层级列迁移](../migrations/20261210_ontology_node_hierarchy.sql) | 维护兼容汇总表 `dops_ontology` 与细粒度真值主表 `dops_ontology_node`（含 `parent_node_ids`/`hierarchy_level`） |
| [resources/ontology](../resources/ontology/) | 全局、行业、客户三份完整示例文档及 HTTP 验收脚本 |

现有 [routes.py](../src/kdb/entrypoints/http/retrieval/routes.py) 只增加本体路由的导入与注册，保留原有 12 个操作。对应函数的 Inputs、Outputs、SQL 契约位于 [function_schema](../function_schema/)，文件名前缀为 `kdb.retrieval.ontology`、`kdb.entrypoints.http.retrieval.ontology` 和 `kdb.entrypoints.cli.tools.ontology_clone`。

service 与 repository 的公开操作使用以下名称；失败后按ID回查直接复用 select_ontology_by_id，不保留 probe 包装。

| 操作 | Service | Repository |
|---|---|---|
| 创建 | `insert_ontology` | `insert_ontology` |
| 详情 | `get_ontology` | `select_ontology_by_id` |
| 列表 | `list_ontologies` | `list_ontologies` |
| 统一更新正文／启停／审核 | `update_ontology` | `update_ontology_document` 或 `update_ontology_status` |
| 原有启停入口 | `update_ontology_status`（委托统一更新） | `update_ontology_status` |
| 软删除 | `delete_ontology` | `delete_ontology` |
| 作用域选取 | `select_ontology` | `select_ontology` |

## 存储及事务

写入所有权已收拢至细粒度主表 **`dops_ontology_node`**（1 行 = 1 个独立节点：`object_type` / `relation` / `value_set` / `rule` / `term` / `manifest`，自带 `node_id`、`ontology_id`、`(client,product,app)`、`data_json`、`usages`、`scenes`、`parent_node_ids`、`hierarchy_level`、`content_hash`、独立 `status`/`audit_status`/`revision`）。`hierarchy_level` 在同一写事务内由多源 BFS 计算（顶点为 0，多路径取最小层级），仅差量批量更新变化行。旧表 **`dops_ontology`** 作为同事务自动聚合生成的整篇兼容汇总快照保留，确保既有 8 个整篇接口对外零感知，并为后续平滑淘汰旧表打好基础。

所有写路径（包括既有整篇接口 `insert_ontology`/`update_ontology`/`update_ontology_status`/`delete_ontology` 与新节点接口 `upsert_ontology_node`/`audit_ontology_nodes`/`delete_ontology_node`）均在同一个 `REPEATABLE READ` 事务内先写 `dops_ontology_node`，再调用 `_materialize_legacy_row` 汇总刷新 `dops_ontology`：整篇替换时按 `(ontology_id, node_key)` 与 `content_hash` 做增量 Diff，未变更节点保留已有审核状态与 `usages`/`scenes`；汇总旧表时若 `manifest` 启用且过审且存在闭合的已过审业务对象，仅汇总已过审闭合子集，避免泄露待审/驳回节点。

旧表 `dops_ontology` 汇总列口径保持不变：

| 字段或索引 | 实际用途 |
|---|---|
| `id` / `ontology_id` | 自增物理主键 / UUID4 hex 对外标识；分别有主键和唯一索引 |
| `client/product/name/alias_name/description` | 从校验后的文档生成的五个投影列，用于筛选、判重和列表展示 |
| `app` | 应用级作用域列（取值 `rf_app_info.id` 字符串），默认值空串，不放入 `data_json`，不可修改；非空时 `client` 不能为空 |
| `status` | `active` 启用或 `inactive` 停用；创建默认 active，与审核状态独立 |
| `audit_status` | `pending` 未审核、`approved` 通过、`rejected` 驳回；创建默认 pending |
| `revision` | 创建为 1；成功替换、切换状态或首次软删时加 1 |
| `del_flag` | 0 正常、1 已删除；软删保留整篇文档 |
| `create_time/update_time` | 毫秒精度时间；对外格式为 `YYYY-MM-DD HH:mm:ss.SSS` |
| 三个普通索引 | `(client,product,app,name,del_flag)`、`(client,product,app,status,audit_status,del_flag)`、`(update_time,id)` |

业务键是 `(client, product, app, name)`。数据库没有该业务键的唯一约束或生成列；插入及整篇替换都在同一写事务内，以 `SELECT ... FOR UPDATE` 检查未删除行，待审、驳回和停用记录同样占用业务键。新建表使用 MySQL 5.7 和 8.0 均支持的 `utf8mb4_unicode_ci`；已有表保留其排序规则，业务名称判重按实际数据库排序规则执行。文档内部名称的比较另用 NFKC + casefold。

每次写入显式开启 REPEATABLE READ 事务，成功 commit，异常 rollback，最后分别关闭游标和连接。MySQL 1213 死锁整笔重试一次；仍失败或锁等待超时返回 503。插入遇到 1062 时重新生成一次 UUID。共享连接器按进程懒加载，沿用大小为 5 的连接池，每次操作设置 `utf8mb4`。连接配置来自 `KDB_MYSQL_CONFIG`，缺省使用项目配置路径。

这些判重约束依赖接口的事务逻辑，直接绕过接口写表不会获得同样的业务保护。写入成功后，service 会另行读取该行组装响应；写入和回查不是一个包含响应快照的事务。

升级旧表依次运行审核字段迁移、字段改名迁移和 [APP 作用域迁移](../migrations/20261206_ontology_app.sql)，最后启动新代码。新增 `app` 列默认空串，同步重建 `idx_scope_name` 和 `idx_scope_status`，已有行自动归属 `app=''`，保留全部审核结果、文档、ID、版本、时间及软删标记。脚本可重复执行。新建表直接具有 `app`、`audit_status` 及对应作用域索引。

## 文档校验顺序

`validate_document` 接收对象或 JSON 对象字符串，按以下顺序处理：

1. 解析对象，检查能否序列化为合法 JSON，按紧凑 UTF-8 字节数检查 10 MiB 上限。
2. 检查 `schema_version`，当前只接受 `1.0`。
3. 递归检查行控制保留字段，并去掉所有字符串值的首尾空白。`extensions` 子树跳过保留字段扫描。
4. 以严格 Pydantic 模型检查结构、类型、枚举、必填项、数量和长度，拒绝未知字段。`client/product` 必须是小写编码，不自动转小写。
5. 检查自由字典大小：根 `llm_hints`、`extensions` 各不超过 64 KiB，节点 `llm_hints` 不超过 16 KiB。
6. 按 NFKC + casefold 比较同集合名称、类内属性名、枚举内值和各节点别名的重复，存储保留去空白后的拼写。节点名称禁止点号和 ASCII 控制字符。
7. 检查属性类型组合：array 需要 item_type，enum 需要 value_set，object 需要 ref；不适用的字段不能附带。
8. 检查 identity、属性 ref/value_set、关系 subject/object、规则 applies_to、术语 refers_to 的目标是否存在。引用比较使用同样的名称折叠方式，不重写引用字符串。
9. 补默认值、排除 None 后，再检查实际存储文档是否超过 10 MiB，并生成五个投影列。

返回的校验问题最多 50 条，包含 `path/reason/message`。文档超过 2 MiB 会记录告警。JSON Schema 表达结构约束；跨节点唯一性、引用及字段组合仍由服务端逻辑检查。

## 8 个接口的实际行为

| 操作 | 处理过程 |
|---|---|
| `POST /insert_ontology` | 校验 `app`、状态和文档（`app` 非空时 `client` 不能为空，不接受 `all`） → 事务判重 → 插入 → 回查元数据；返回 201，不带完整文档 |
| `POST /get_ontology` | 默认只返回未软删且 approved 的记录；可选 body.`app` 不传不限制、传错返 404（不接受 `all`）；支持 full/document/outline，可显式筛选 pending/rejected/all，软删筛选独立 |
| `POST /list_ontologies` | 按作用域（`app` 缺省只查 `app=''`，传具体值查单个 APP，传 `all` 查全部）、启停状态、审核状态、关键词和删除标记筛选，默认未删且 approved，分页返回元数据；查询投影不加载整篇文档 |
| `POST /update_ontology` | 统一更新：不传 data_json 时只改指定启停/审核状态；传正文时校验完整文档、禁止改 `(client,product,app)`、在同 `(client,product,app)` 下事务判重；body.`app` 不传保持原值，显式传不同值返回 409；两种方式都校验 revision 并回 meta |
| `POST /update_ontology_status` | 保留原有启停入口，status 必填，可选 body.`app`（不传保持原值，传不同值返回 409），不接受 audit_status；委托 update_ontology，仅改启停而保留正文和审核结果 |
| `POST /delete_ontology` | 软删除；revision 与 `app` 可选（`app` 不传不限制，传错返回 404 且不删除）；已删除行匹配时重复调用成功，版本不再增加；不存在返回 404 |
| `POST /select_ontology` | 从 active、approved、未删除行中按 6 层优先级选出一个本体；不合并文档，其他 APP 行不参与。常用精确查询优先走 `list_ontologies`/`get_ontology`，跨层回落应慎重调用 |
| `GET /ontology_meta` | 返回结构版本、枚举（含 `app_client_product`/`app_client`）和限制，不创建数据库连接 |

update_ontology、update_ontology_status 的 SQL 条件包含 `ontology_id/revision/del_flag=0`。更新行数为 0 后回查：不存在或已删除返回 404，仍存在则返回 409 和当前 revision。update_ontology 可以修改名称，未指定 status 时沿用当前状态；提供正文且未指定 audit_status 时重置为 pending（未审核），也可显式指定审核结果；未提供正文时只更新传入的状态，另一状态和完整文档不变。显式传入与当前行不同的 `app` 返回 409 `ONTOLOGY_SCOPE_IMMUTABLE`。空更新 400，显式 null 正文 422；不存在/已删仍 404。delete_ontology 在带 `app` 时 SQL 附带 `app=%s`，并在回查核对 `row.app == app`，不匹配返回 404；已删除且匹配时保持幂等，即使携带旧 revision 也返回已删除结果。

full 包含行元数据（含 `app`）、删除标记、完整文档和文档字节数；document 顶层返回 `ontology_id/app/status/audit_status/revision/document`；outline 返回元数据（含 `app`）、类/属性名称及各集合计数。列表只返回元数据（含 `app`），不返回 `data_json`。所有写响应和读视图都包含 `app` 与两个状态；详情不满足 `app`/审核/软删筛选返回 404。

成功响应采用 `success/message` 加业务字段。错误响应采用 `success=false/code/message/details`：参数错误 400、未找到 404、业务键或版本或作用域冲突 409、文档过大 413、文档校验失败 422、数据库不可用 503、其他存储错误 500。错误处理器按匹配路由的 ontology tag 区分作用范围，其他路径沿用已有处理器。

ID 统一从 body.ontology_id 取得，删除的 revision 也移到 body；get_ontology 的 view/include_deleted/audit_status 和 list_ontologies 的筛选、分页继续使用 query。默认分页复用 DEFAULT_PAGE_SIZE=100，service 统一检查范围并返回带字段路径的400，路由只解析类型。创建及其他写入返回 OntologyMeta；详情为 Full/Outline 联合类型，列表为 OntologyListItem，选取为 SelectedOntologyDocument/Outline 联合类型。

## 搜索和作用域选取

列表中，未传 client/product 表示不按该字段过滤，传空串表示只取公用作用域；`app` 缺省或传空串只查 `app=''`（与旧版隔离），传具体值只查对应单个 APP，传 `all` 才返回全部（并通过返回的 `app` 字段区分）；显式传 `client=''` 且 `app` 非空返回 400。默认只返回未软删且审核通过的记录，audit_status=pending/rejected/all 可显式调整；include_deleted 与审核筛选相互独立，默认不过滤启停状态。默认每页 100，最多 100。q 匹配名称、说明及别名；deep=1 以 OR 方式额外匹配完整 JSON。`!/%/_` 在 LIKE 查询中转义为字面量。

关键词排序分值为：名称精确 100、别名精确 90、名称前缀 70、名称包含 50、其他命中 20，再按更新时间和 id 倒序。别名精确匹配使用 JSON_CONTAINS，区分拉丁大小写；别名包含匹配不区分大小写。deep 查询会扫描文档，不使用全文索引。

select_ontology 的优先级为应用+客户+产品（`app_client_product`） → 应用+客户（`app_client`） → 客户+产品（`client_product`） → 客户（`client`） → 行业（`industry`） → 全局（`global`）。不接受 `app=all`；传 `app` 时必须同时带 `client`（否则 400），仅该 `app`（同 `client`）和 `app=''` 的 active、approved、未删除行进入候选，其他 APP 的行不参与；可按 name 进一步精确筛选，同层按更新时间及 id 倒序选一行。

只传 client（及可选 app）不传 product 时，优先同层 product 为空的通用行；如果没有，允许选同层最近更新的行业行。`fallback` 严格按选中行的 `(client,product,app)` 是否等于请求作用域计算。未匹配返回成功响应、`ontology=null`、`scope=none`。`include_document=false` 返回大纲，默认返回选中文档；各层本体不会继承、拼接或补齐。日常精确按 APP 获取请优先用 `list_ontologies`/`get_ontology`，跨层回落的 `select_ontology` 应慎重调用。

## 模板克隆与实际取舍

克隆 CLI 先调用同一 select_ontology 逻辑选源（支持可选 `--source-app`，默认空串），因此可能选中回落层；随后校验源文档、深拷贝、改写目标 client/product、再次校验，再调用 insert_ontology（支持可选 `--target-app`，默认空串）。默认创建 active + pending，克隆件不继承源的审核结果；dry-run 只解析、校验和输出摘要（含 `app`），不写入。目标 product 未指定时使用请求的 source-product。模板后续修改不自动传播到已克隆客户或应用。

对原设计中矛盾或遗漏处，实际采用以下口径：deep 搜索使用额外 OR；client-only 允许客户行业回落；fallback 采用作用域比较公式；写事务显式使用 REPEATABLE READ 并重试一次死锁；归一化补默认值后重新检查文档上限；insert 返回生成 ID 供回查，document 采用独立响应模型，删除结果保留 del_flag。详细说明见 [API 文档中的实现口径](api.md#v8-设计中相互矛盾处的实现口径)。

审核状态统一由insert_ontology/update_ontology维护，默认未审核；没有独立审核API。insert_ontology当前按单条记录接收审核状态。沿用原认证行为；不新增审核人、审核意见、审批流程或审核历史表。

本期没有元素级 CRUD、继承合并、历史版本表、ES 同步、embedding、前端页面或新增认证体系。软删记录保留删除时文档，但 revision 并不表示保存了每次历史快照。生产库迁移和生产上线属于部署动作，不由导入模块自动触发。

## 已配套的验证代码

| 位置 | 覆盖内容 |
|---|---|
| [tests/retrieval/ontology](../tests/retrieval/ontology/) | 文档校验、Schema 一致性、业务服务、HTTP 协议、SQL 参数与异常、资源清理及克隆 |
| [test_mysql_repository.py](../tests/integrations/ontology/test_mysql_repository.py) | 真实 MySQL 建表、业务键冲突、并发创建、版本更新、软删重建、Unicode、搜索、投影和作用域选择 |
| [acceptance.sh](../resources/ontology/acceptance.sh) | 17 步 HTTP 流程：创建默认状态、独立审核/启停、查询可见性、修改后待审、回落、旧版本拒绝、软删重建及不同 product 同名 |
| [test_business_http_contract.py](../tests/retrieval/test_business_http_contract.py) / [test_service_contracts.py](../tests/entry_smoke/test_service_contracts.py) | 原 12 个检索操作的协议回归；保留原 OpenAPI 快照，允许新增本体路径 |

离线与真实数据库测试分别运行，默认离线守卫保持启用。真实 MySQL 测试要求显式开关及专用测试库。执行入口和范围见 [测试说明](testing.md)；机器执行结果、服务状态及部署配置保存在仓库外，不包含于源码提交。
