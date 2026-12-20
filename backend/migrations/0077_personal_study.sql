CREATE TABLE assessment.personal_questions (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    question_id text NOT NULL,
    question jsonb NOT NULL,
    favorite boolean NOT NULL DEFAULT false,
    imported_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (actor_id, question_id)
);
CREATE TABLE assessment.personal_answers (
    actor_id uuid NOT NULL,
    command_id uuid NOT NULL,
    question_id text NOT NULL,
    answer text NOT NULL,
    correct boolean,
    answered_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (actor_id, command_id),
    FOREIGN KEY (actor_id,question_id) REFERENCES assessment.personal_questions(actor_id,question_id)
);
CREATE INDEX personal_question_history ON assessment.personal_answers(actor_id,question_id,answered_at);
CREATE TABLE knowledge.reader_marks (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    id uuid NOT NULL,
    document_id uuid NOT NULL,
    revision int NOT NULL,
    locator jsonb NOT NULL,
    PRIMARY KEY(actor_id,id),
    FOREIGN KEY(document_id,revision) REFERENCES knowledge.document_versions(document_id,revision)
);
CREATE INDEX reader_marks_document ON knowledge.reader_marks(actor_id,document_id,revision);
ALTER TABLE tutor.turns ADD COLUMN selected_passage jsonb;
CREATE TABLE tutor.teaching_style_edits (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    dimension text NOT NULL,
    revision int NOT NULL,
    choice text NOT NULL,
    edited_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(actor_id, dimension, revision)
);
CREATE TABLE learning.personal_notes (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    id uuid NOT NULL,
    title text NOT NULL,
    body text NOT NULL,
    revision int NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(actor_id,id)
);
