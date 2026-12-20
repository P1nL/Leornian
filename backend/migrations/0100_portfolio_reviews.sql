CREATE TABLE assessment.portfolio_reviews (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    version_id uuid NOT NULL REFERENCES learning.portfolio_versions(id),
    level text NOT NULL CHECK (level IN ('stage', 'course')),
    run_id uuid NOT NULL UNIQUE REFERENCES runtime.runs(id),
    rubric jsonb NOT NULL,
    course_model jsonb,
    result jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    CHECK ((result IS NULL) = (completed_at IS NULL))
);

CREATE INDEX portfolio_reviews_for_version
    ON assessment.portfolio_reviews(actor_id, version_id, level, created_at DESC);

-- Two tabs can join the same run. Their request keys must also replay that run after a failure.
CREATE TABLE assessment.portfolio_review_requests (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    request_key text NOT NULL,
    review_id uuid NOT NULL REFERENCES assessment.portfolio_reviews(id),
    PRIMARY KEY (actor_id, request_key)
);
