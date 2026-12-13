-- Add persisted L2-normalized float32 node embedding columns to dops_ontology_node.
-- Safe to rerun. Compatible with MySQL 5.7 and 8.0.
SET @node_has_embedding = (
  SELECT COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'dops_ontology_node' AND COLUMN_NAME = 'embedding'
);
SET @node_embedding_ddl = IF(@node_has_embedding = 0,
  'ALTER TABLE `dops_ontology_node`
     ADD COLUMN `embedding` BLOB NULL COMMENT ''L2归一化float32节点向量字节流（1024维=4096B）；NULL表示未算或降级跳过'' AFTER `content_hash`,
     ADD COLUMN `embedding_model` VARCHAR(64) NOT NULL DEFAULT '''' COMMENT ''生成embedding的模型标识，如text-embedding-v3:1024'' AFTER `embedding`,
     ADD COLUMN `embedding_content_hash` CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT '''' COMMENT ''生成embedding对应的content_hash，用于按内容变更增量重算'' AFTER `embedding_model`',
  'SELECT 1'
);
PREPARE node_embedding_upgrade FROM @node_embedding_ddl;
EXECUTE node_embedding_upgrade;
DEALLOCATE PREPARE node_embedding_upgrade;
