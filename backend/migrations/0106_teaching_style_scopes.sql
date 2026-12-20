ALTER TABLE tutor.teaching_style_edits
    ADD COLUMN scope text NOT NULL DEFAULT 'global',
    DROP CONSTRAINT teaching_style_edits_pkey,
    ADD PRIMARY KEY (actor_id, scope, dimension, revision);
