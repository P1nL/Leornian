ALTER TABLE tutor.teaching_sessions
    ALTER COLUMN continuation_policy SET DEFAULT 'after_result.v1';

UPDATE tutor.teaching_sessions AS session
SET continuation_policy = 'after_result.v1'
WHERE session.continuation_policy = 'manual'
  AND NOT EXISTS (
      SELECT 1
      FROM tutor.teaching_session_commands AS decision
      WHERE decision.conversation_id = session.conversation_id
        AND decision.command->>'action' = 'set_continuation_policy'
  );
