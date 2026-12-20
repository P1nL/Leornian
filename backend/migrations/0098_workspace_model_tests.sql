-- Catalog models use workspace string identifiers in the immutable request.
-- Legacy connection tests keep their original foreign keys and operation id.
ALTER TABLE platform.model_connection_tests
    ALTER COLUMN connection_id DROP NOT NULL,
    ALTER COLUMN profile_id DROP NOT NULL,
    ADD COLUMN workspace_operation uuid,
    ADD CONSTRAINT model_test_target CHECK (
        (workspace_operation IS NULL AND connection_id IS NOT NULL AND profile_id IS NOT NULL)
        OR (workspace_operation IS NOT NULL AND connection_id IS NULL AND profile_id IS NULL
            AND request ? 'profile_id' AND request ? 'model_id')
    );
