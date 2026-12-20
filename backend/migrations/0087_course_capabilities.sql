CREATE TABLE tutor.disabled_course_features (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    feature text NOT NULL CHECK(feature IN ('hints','demonstrations','practice','examples')),
    PRIMARY KEY(actor_id,feature)
);
ALTER TABLE tutor.turns ADD COLUMN disabled_course_features text[] NOT NULL DEFAULT '{}';
