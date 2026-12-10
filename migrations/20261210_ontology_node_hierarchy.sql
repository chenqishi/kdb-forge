-- Add explicit parent_node_ids and shortest-path hierarchy_level to dops_ontology_node.
-- Safe to rerun. Compatible with MySQL 5.7 and 8.0.
SET @node_has_parent_ids = (
  SELECT COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'dops_ontology_node' AND COLUMN_NAME = 'parent_node_ids'
);
SET @node_hierarchy_ddl = IF(@node_has_parent_ids = 0,
  'ALTER TABLE `dops_ontology_node`
     ADD COLUMN `parent_node_ids` JSON NULL COMMENT ''显式父节点node_id数组（空数组/NULL表示由关系自动推导或为顶点）'' AFTER `scenes`,
     ADD COLUMN `hierarchy_level` SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT ''图最短路径层级（顶点为0，多路径取最小层级）'' AFTER `parent_node_ids`,
     ADD INDEX `idx_scope_level` (`client`, `product`, `app`, `hierarchy_level`, `status`, `audit_status`, `del_flag`)',
  'SELECT 1'
);
PREPARE node_hierarchy_upgrade FROM @node_hierarchy_ddl;
EXECUTE node_hierarchy_upgrade;
DEALLOCATE PREPARE node_hierarchy_upgrade;
UPDATE `dops_ontology_node` SET `parent_node_ids` = JSON_ARRAY() WHERE `parent_node_ids` IS NULL;
ALTER TABLE `dops_ontology_node`
  MODIFY COLUMN `parent_node_ids` JSON NOT NULL COMMENT '显式父节点node_id数组（空数组表示由关系自动推导或为顶点）';
