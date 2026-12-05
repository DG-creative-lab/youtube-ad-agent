"""Additive campaign-intake command receipts; prior migrations stay frozen."""
DDL = (
    '''CREATE TABLE campaign_intake_commands (
       client_id TEXT NOT NULL, brand_id TEXT NOT NULL, workspace_id TEXT NOT NULL, installation_id TEXT NOT NULL,
       actor_id TEXT NOT NULL, operation_id TEXT NOT NULL, input_hash TEXT NOT NULL, result TEXT NOT NULL,
       PRIMARY KEY(client_id,brand_id,workspace_id,installation_id,actor_id,operation_id))''',
    '''CREATE TRIGGER campaign_intake_owner BEFORE INSERT ON campaign_intake_commands
       WHEN NOT EXISTS(SELECT 1 FROM brand_workspaces WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id
       AND workspace_id=NEW.workspace_id AND installation_id=NEW.installation_id)
       BEGIN SELECT RAISE(ABORT,'Intake workspace unavailable'); END''',
    *(f"CREATE TRIGGER campaign_intake_no_{op.lower()} BEFORE {op} ON campaign_intake_commands BEGIN SELECT RAISE(ABORT,'Intake history is immutable'); END" for op in ('UPDATE', 'DELETE')),
    '''CREATE TRIGGER campaign_intake_no_replace BEFORE INSERT ON campaign_intake_commands
       WHEN EXISTS(SELECT 1 FROM campaign_intake_commands WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id
       AND workspace_id=NEW.workspace_id AND installation_id=NEW.installation_id AND actor_id=NEW.actor_id AND operation_id=NEW.operation_id)
       BEGIN SELECT RAISE(ABORT,'Intake operation is immutable'); END''',
)
