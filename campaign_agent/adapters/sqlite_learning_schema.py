"""Additive decision receipts; source observations stay with their existing owner."""
DDL = (
    '''CREATE TABLE campaign_learning_decisions (
        client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL,
        actor_id TEXT NOT NULL, operation_id TEXT NOT NULL, finding_id TEXT NOT NULL,
        id TEXT NOT NULL UNIQUE, input_hash TEXT NOT NULL, decision TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY(client_id,brand_id,campaign_id,actor_id,operation_id))''',
    '''CREATE INDEX campaign_learning_finding ON campaign_learning_decisions(client_id,brand_id,campaign_id,finding_id)''',
    '''CREATE TRIGGER campaign_learning_owner BEFORE INSERT ON campaign_learning_decisions
        WHEN NOT EXISTS(SELECT 1 FROM instruction_findings f JOIN instruction_tests t
            ON t.id=json_extract(f.snapshot,'$.test_id') AND t.client_id=f.client_id AND t.brand_id=f.brand_id
            JOIN campaign_owners c ON c.campaign_id=t.campaign_id AND c.client_id=f.client_id AND c.brand_id=f.brand_id
            WHERE f.id=NEW.finding_id AND f.client_id=NEW.client_id AND f.brand_id=NEW.brand_id AND t.campaign_id=NEW.campaign_id)
        BEGIN SELECT RAISE(ABORT,'Learning finding owner unavailable'); END''',
    *(f"CREATE TRIGGER campaign_learning_no_{op.lower()} BEFORE {op} ON campaign_learning_decisions BEGIN SELECT RAISE(ABORT,'Learning decisions are immutable'); END" for op in ('UPDATE','DELETE')),
    '''CREATE TRIGGER campaign_learning_no_replace BEFORE INSERT ON campaign_learning_decisions
        WHEN EXISTS(SELECT 1 FROM campaign_learning_decisions WHERE id=NEW.id OR (client_id=NEW.client_id AND brand_id=NEW.brand_id
            AND campaign_id=NEW.campaign_id AND actor_id=NEW.actor_id AND operation_id=NEW.operation_id))
        BEGIN SELECT RAISE(ABORT,'Learning operation is immutable'); END''',
)
