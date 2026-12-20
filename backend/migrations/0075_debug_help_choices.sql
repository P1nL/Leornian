-- The owning turn supplies the learner, teaching context, date and original message.
ALTER TABLE tutor.turns ADD COLUMN debug_help_choice jsonb;
CREATE INDEX tutor_debug_help_choices ON tutor.turns (conversation_id, created_at DESC)
    WHERE debug_help_choice IS NOT NULL;
