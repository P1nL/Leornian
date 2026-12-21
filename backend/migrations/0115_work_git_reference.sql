ALTER TABLE learning.portfolio_versions
    ADD COLUMN git_commit text,
    ADD COLUMN git_changes text[],
    ADD CONSTRAINT work_git_source CHECK (
        (git_commit IS NULL AND git_changes IS NULL)
        OR (local_files IS NOT NULL AND git_commit IS NOT NULL AND git_changes IS NOT NULL)
    );
