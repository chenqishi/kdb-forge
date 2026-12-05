-- Run after 20261118_ontology_status_rename.sql on an existing table.
-- Fresh installs already include `app` and updated scope indexes. Safe to rerun.
SET @ontology_has_app = (
  SELECT COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'dops_ontology' AND COLUMN_NAME = 'app'
);
SET @ontology_app_ddl = IF(@ontology_has_app = 0,
  'ALTER TABLE `dops_ontology`
     ADD COLUMN `app` VARCHAR(64) NOT NULL DEFAULT '''' COMMENT ''应用ID（rf_app_info.id）；空串=不限/客户级'' AFTER `product`,
     DROP INDEX `idx_scope_name`,
     ADD INDEX `idx_scope_name` (`client`,`product`,`app`,`name`,`del_flag`),
     DROP INDEX `idx_scope_status`,
     ADD INDEX `idx_scope_status` (`client`,`product`,`app`,`status`,`audit_status`,`del_flag`)',
  'SELECT 1'
);
PREPARE ontology_app_upgrade FROM @ontology_app_ddl;
EXECUTE ontology_app_upgrade;
DEALLOCATE PREPARE ontology_app_upgrade;
