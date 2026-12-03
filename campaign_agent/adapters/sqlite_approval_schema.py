"""Additive approval lifecycle migration; legacy approval rows are untouched."""

DDL = (
    "CREATE TABLE package_approval_grants (client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0), fingerprint TEXT NOT NULL, id TEXT NOT NULL PRIMARY KEY, previous_id TEXT NOT NULL, policy TEXT NOT NULL, actor_id TEXT NOT NULL, approved_at REAL NOT NULL, expires_at REAL NOT NULL CHECK(expires_at>approved_at), authority TEXT NOT NULL, snapshot TEXT NOT NULL, UNIQUE(client_id,brand_id,campaign_id,revision,fingerprint,previous_id))",
    "CREATE TABLE package_approval_revocations (client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0), fingerprint TEXT NOT NULL, approval_id TEXT NOT NULL PRIMARY KEY, actor_id TEXT NOT NULL, revoked_at REAL NOT NULL, reason TEXT NOT NULL)",
    "CREATE TABLE package_approval_commands (client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL, actor_id TEXT NOT NULL, operation TEXT NOT NULL CHECK(operation IN ('approve','revoke','export')), request_id TEXT NOT NULL, input_hash TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(client_id,brand_id,campaign_id,actor_id,operation,request_id))",
    "CREATE TRIGGER package_approval_grants_no_update BEFORE UPDATE ON package_approval_grants BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_grants_no_delete BEFORE DELETE ON package_approval_grants BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_grants_no_replace BEFORE INSERT ON package_approval_grants WHEN EXISTS(SELECT 1 FROM package_approval_grants WHERE id=NEW.id OR (client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND revision=NEW.revision AND fingerprint=NEW.fingerprint AND previous_id=NEW.previous_id)) BEGIN SELECT RAISE(ABORT,'Approval identity is immutable'); END",
    "CREATE TRIGGER package_approval_grants_owner BEFORE INSERT ON package_approval_grants WHEN NOT EXISTS(SELECT 1 FROM campaign_owners WHERE campaign_id=NEW.campaign_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id) BEGIN SELECT RAISE(ABORT,'Approval owner unavailable'); END",
    "CREATE TRIGGER package_approval_revocations_no_update BEFORE UPDATE ON package_approval_revocations BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_revocations_no_delete BEFORE DELETE ON package_approval_revocations BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_revocations_no_replace BEFORE INSERT ON package_approval_revocations WHEN EXISTS(SELECT 1 FROM package_approval_revocations WHERE approval_id=NEW.approval_id) BEGIN SELECT RAISE(ABORT,'Approval identity is immutable'); END",
    "CREATE TRIGGER package_approval_revocations_owner BEFORE INSERT ON package_approval_revocations WHEN NOT EXISTS(SELECT 1 FROM campaign_owners WHERE campaign_id=NEW.campaign_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id) BEGIN SELECT RAISE(ABORT,'Approval owner unavailable'); END",
    "CREATE TRIGGER package_approval_commands_no_update BEFORE UPDATE ON package_approval_commands BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_commands_no_delete BEFORE DELETE ON package_approval_commands BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_commands_no_replace BEFORE INSERT ON package_approval_commands WHEN EXISTS(SELECT 1 FROM package_approval_commands WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND actor_id=NEW.actor_id AND operation=NEW.operation AND request_id=NEW.request_id) BEGIN SELECT RAISE(ABORT,'Approval identity is immutable'); END",
    "CREATE TRIGGER package_approval_commands_owner BEFORE INSERT ON package_approval_commands WHEN NOT EXISTS(SELECT 1 FROM campaign_owners WHERE campaign_id=NEW.campaign_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id) BEGIN SELECT RAISE(ABORT,'Approval owner unavailable'); END",
    "CREATE TRIGGER package_approval_revocations_subject BEFORE INSERT ON package_approval_revocations WHEN NOT EXISTS(SELECT 1 FROM package_approval_grants WHERE id=NEW.approval_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND revision=NEW.revision AND fingerprint=NEW.fingerprint) BEGIN SELECT RAISE(ABORT,'Approval subject unavailable'); END",
    "CREATE TRIGGER package_approval_grants_previous BEFORE INSERT ON package_approval_grants WHEN NEW.previous_id<>'' AND NOT EXISTS(SELECT 1 FROM package_approval_grants WHERE id=NEW.previous_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND revision=NEW.revision AND fingerprint=NEW.fingerprint) BEGIN SELECT RAISE(ABORT,'Approval predecessor unavailable'); END",
)


REVIEW_COMMAND_DDL = (
    "CREATE TABLE command_store_identity (singleton INTEGER PRIMARY KEY CHECK(singleton=1), token TEXT NOT NULL)",
    "INSERT INTO command_store_identity VALUES(1,lower(hex(randomblob(16))))",
    "CREATE TABLE campaign_edit_commands (client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL, actor_id TEXT NOT NULL, operation_id TEXT NOT NULL, input_hash TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(client_id,brand_id,campaign_id,actor_id,operation_id))",
    "CREATE TRIGGER campaign_edit_commands_no_update BEFORE UPDATE ON campaign_edit_commands BEGIN SELECT RAISE(ABORT,'Command receipts are immutable'); END",
    "CREATE TRIGGER campaign_edit_commands_no_delete BEFORE DELETE ON campaign_edit_commands BEGIN SELECT RAISE(ABORT,'Command receipts are immutable'); END",
    "CREATE TRIGGER campaign_edit_commands_no_replace BEFORE INSERT ON campaign_edit_commands WHEN EXISTS(SELECT 1 FROM campaign_edit_commands WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND actor_id=NEW.actor_id AND operation_id=NEW.operation_id) BEGIN SELECT RAISE(ABORT,'Command identity is immutable'); END",
    "CREATE TRIGGER campaign_edit_commands_owner BEFORE INSERT ON campaign_edit_commands WHEN NOT EXISTS(SELECT 1 FROM campaign_owners WHERE campaign_id=NEW.campaign_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id) BEGIN SELECT RAISE(ABORT,'Command owner unavailable'); END",
)

