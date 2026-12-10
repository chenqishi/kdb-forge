-- Create fine-grained ontology node table (1 row = 1 independently auditable/searchable node).
-- Safe to rerun. Compatible with MySQL 5.7 and 8.0 (utf8mb4_unicode_ci, no DEFAULT on JSON columns).
CREATE TABLE IF NOT EXISTS `dops_ontology_node` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '物理主键',
  `node_id`       CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '对外稳定唯一ID（UUID4 hex）',
  `ontology_id`   CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '所属本体分组ID（过渡期等于dops_ontology.ontology_id）',
  `client`        VARCHAR(64)  NOT NULL DEFAULT '' COMMENT '客户编码（小写）；空串=公用',
  `product`       VARCHAR(64)  NOT NULL DEFAULT '' COMMENT '行业/产品线编码（小写）；空串=不限',
  `app`           VARCHAR(64)  NOT NULL DEFAULT '' COMMENT '应用ID（rf_app_info.id）；空串=不限/客户级',
  `node_type`     VARCHAR(32)  NOT NULL COMMENT '节点类型：object_type/relation/value_set/rule/term/manifest',
  `node_key`      VARCHAR(191) NOT NULL COMMENT '组内稳定逻辑键：node_type:nfkc_casefold(name)；manifest固定manifest:__root__',
  `name`          VARCHAR(255) NOT NULL COMMENT '主名称（投影自data_json，保留原大小写）',
  `alias_name`    JSON         NOT NULL COMMENT '别名数组（投影自data_json，无别名存[]）',
  `description`   VARCHAR(2048) NOT NULL DEFAULT '' COMMENT '一句话简述（投影自data_json）',
  `data_json`     JSON         NOT NULL COMMENT '节点完整本体结构（直接复用OntologyDocument节点定义，便于拓展）',
  `usages`        JSON         NOT NULL COMMENT '消费用途枚举数组：retrieval/answer_context/answer_policy/routing/modeling',
  `scenes`        JSON         NOT NULL COMMENT '业务适用场景标签数组，[]表示该作用域下通用',
  `content_hash`  CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '规范化data_json的SHA-256，整篇导入Diff防连坐重审',
  `status`        VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT '独立生效状态：active/inactive',
  `audit_status`  VARCHAR(16)  NOT NULL DEFAULT 'pending' COMMENT '独立审核状态：pending/approved/rejected',
  `revision`      INT UNSIGNED NOT NULL DEFAULT 1 COMMENT '单节点乐观锁版本号，每次写+1',
  `create_time`   DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '创建时间',
  `update_time`   DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3) COMMENT '更新时间',
  `del_flag`      TINYINT      NOT NULL DEFAULT 0 COMMENT '0正常；1软删',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_node_id` (`node_id`),
  KEY `idx_ontology_key` (`ontology_id`, `node_key`, `del_flag`),
  KEY `idx_scope_type_status` (`client`, `product`, `app`, `node_type`, `status`, `audit_status`, `del_flag`),
  KEY `idx_audit_queue` (`audit_status`, `status`, `del_flag`, `update_time`, `id`),
  KEY `idx_scope_name` (`client`, `product`, `app`, `name`, `del_flag`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='细粒度业务本体节点表（1行=1个独立可审核、可检索的本体节点；唯一写入真值源）';
