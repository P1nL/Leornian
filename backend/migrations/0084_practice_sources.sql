CREATE TABLE assessment.personal_question_sources (
    actor_id uuid NOT NULL,
    question_id text NOT NULL,
    filename text NOT NULL,
    PRIMARY KEY (actor_id,question_id,filename),
    FOREIGN KEY (actor_id,question_id)
        REFERENCES assessment.personal_questions(actor_id,question_id)
);
