-- A stock PostgreSQL installation can serve the same indexes without the extension.
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_available_extensions WHERE name = 'vector') THEN
        CREATE EXTENSION IF NOT EXISTS vector;
    END IF;
EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'Database administrator can enable vector later.';
END $$;

ALTER TABLE knowledge.course_material_engines
    ADD COLUMN policy jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN revision integer NOT NULL DEFAULT 1;
ALTER TABLE knowledge.material_searches ADD COLUMN ranking_policy jsonb;
ALTER TABLE knowledge.material_jobs ADD COLUMN chunk_policy jsonb;
