-- The array remains authoritative on all installations, including databases
-- upgraded from PostgreSQL without pgvector. A late installation runs this again.
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_extension WHERE extname='vector')
       AND to_regtype('vector') IS NOT NULL
       AND NOT EXISTS (
           SELECT FROM pg_attribute
           WHERE attrelid='knowledge.material_chunks'::regclass
               AND attname='exact_embedding' AND NOT attisdropped
       ) THEN
        ALTER TABLE knowledge.material_chunks
            ADD COLUMN exact_embedding vector GENERATED ALWAYS AS (
                CASE WHEN cardinality(embedding) BETWEEN 1 AND 16000 THEN embedding::vector END
            ) STORED,
            ADD COLUMN embedding_size integer GENERATED ALWAYS AS (cardinality(embedding)) STORED;
    END IF;
END $$;
