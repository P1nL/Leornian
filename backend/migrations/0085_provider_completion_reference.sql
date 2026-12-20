-- An empty reference means the same exchange reported conflicting identities.
ALTER TABLE runtime.external_calls ADD COLUMN provider_completion_id text;
