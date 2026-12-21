ALTER TABLE execution.work_grants
    ADD COLUMN input_roots jsonb NOT NULL DEFAULT '{}';
