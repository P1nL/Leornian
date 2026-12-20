ALTER TABLE learning.node_profile_revisions
    ADD COLUMN disputed_prior uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN use_prior boolean NOT NULL DEFAULT true;
