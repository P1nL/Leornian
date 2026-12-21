-- Each new course association gets a distinct lifetime, including after relinking.
ALTER TABLE learning.work_links ADD COLUMN discussion_id uuid NOT NULL DEFAULT gen_random_uuid();
ALTER TABLE learning.work_threads
    DROP CONSTRAINT work_threads_work_id_path_start_offset_selection_length_rev_key,
    ADD COLUMN scope_id uuid,
    ADD COLUMN opened_at timestamptz NOT NULL DEFAULT now(),
    ADD UNIQUE (work_id, scope_id, path, start_offset, selection_length, revision);

-- Preserve old native histories. Only assign threads with an explicit owner and scope.
UPDATE learning.work_threads t
SET scope_id = CASE WHEN s.work_context->>'plan_id' IS NULL THEN w.id ELSE l.discussion_id END
FROM learning.works w
JOIN runtime.collaboration_sessions s ON s.actor_id = w.actor_id
    AND s.work_context->>'work_id' = w.id::text
LEFT JOIN learning.work_links l ON l.work_id = w.id
    AND s.work_context->>'plan_id' = l.plan_id::text
    AND s.work_context->>'plan_revision' = l.plan_revision::text
    AND s.work_context->>'node_key' = l.node_key
WHERE t.work_id = w.id AND w.detached_at IS NULL
  AND s.session_key = replace(t.session_id::text, '-', '');
