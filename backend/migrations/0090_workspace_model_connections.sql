ALTER TABLE platform.model_connections
    ADD COLUMN workspace_provider_id text,
    ADD COLUMN workspace_operation text,
    ADD CHECK (
        (workspace_provider_id IS NULL AND workspace_operation IS NULL)
        OR (workspace_provider_id IS NOT NULL AND workspace_operation IS NOT NULL
            AND workspace_operation IN ('chat', 'embedding', 'ocr', 'rerank'))
    );

CREATE UNIQUE INDEX model_connections_workspace_provider_operation
    ON platform.model_connections(actor_id, workspace_provider_id, workspace_operation)
    WHERE workspace_provider_id IS NOT NULL AND NOT deleted;
