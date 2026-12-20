CREATE TABLE learning.personal_schedule (
    actor_id uuid NOT NULL REFERENCES identity.learners(id), id uuid NOT NULL,
    title text NOT NULL, starts_local timestamp NOT NULL, zone text NOT NULL,
    occurrences int NOT NULL CHECK(occurrences BETWEEN 1 AND 52),
    created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(actor_id,id)
);
