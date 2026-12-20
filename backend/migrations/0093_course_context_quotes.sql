CREATE TABLE tutor.context_quotes (
    turn_id uuid PRIMARY KEY REFERENCES tutor.turns(id) ON DELETE CASCADE,
    start_offset integer NOT NULL CHECK (start_offset >= 0),
    end_offset integer NOT NULL CHECK (end_offset > start_offset AND end_offset <= start_offset + 240)
);
