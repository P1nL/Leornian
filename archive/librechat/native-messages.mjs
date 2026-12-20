import { nativeReplyOutcome } from './native-reply-outcome.mjs';

/** Both frontends use the same original turn IDs, branch grouping, and terminal outcomes. */
export function nativeMessages(snapshot, conversationId, turns =
  snapshot.turns.find((page) => page.conversation_id === conversationId)?.turns ?? []) {
  let parentMessageId = '00000000-0000-0000-0000-000000000000';
  return turns.filter((turn) => turn.purpose !== 'item_supply').flatMap((turn) => {
    const automatic = turn.teaching_intent_id != null;
    const user = { conversationId, messageId: `${turn.id}:user`, parentMessageId, isCreatedByUser: true,
      text: turn.user_text, sender: snapshot.actor.display_name, createdAt: turn.created_at,
      updatedAt: turn.created_at, endpoint: 'openAI', model: 'Leornian',
      leornianFocus: turn.context_focus, leornianPurpose: turn.purpose,
      ...(turn.teaching_branch_id ? { leornianBranchId: turn.teaching_branch_id } : {}) };
    if (!automatic) parentMessageId = user.messageId;
    const stages = (turn.stage_replies ?? []).map((reply) => {
      const message = { ...user, messageId: `${turn.id}:stage:${reply.id}`, parentMessageId,
        isCreatedByUser: false, text: reply.text, sender: 'Tutor',
        ...(reply.thinking_text || reply.thinking_steps?.length ? { content: [
          { type: 'think', think: reply.thinking_text ?? '', leornian_steps: reply.thinking_steps ?? [],
            leornian_key: `${snapshot.actor.id}:${turn.id}:stage:${reply.id}` },
          { type: 'text', text: reply.text },
        ] } : {}),
        createdAt: reply.created_at, updatedAt: reply.created_at };
      parentMessageId = message.messageId;
      return message;
    });
    const steps = turn.thinking_steps ?? [];
    const traceOnly = (steps.length || turn.thinking_text?.trim()) &&
      !steps.some((step) => step.status === 'running') &&
      !snapshot.runs?.some((run) => run.turn_id === turn.id &&
        ['queued', 'running', 'blocked_unknown'].includes(run.status));
    const outcome = nativeReplyOutcome(snapshot, turn);
    if (!turn.assistant_text?.trim() && !traceOnly && !outcome) {
      return automatic ? stages : [user, ...stages];
    }
    const assistant = { ...user, messageId: `${turn.id}:assistant`, parentMessageId,
      isCreatedByUser: false, text: turn.assistant_text ?? '', sender: 'Tutor',
      ...(outcome ? { leornianOutcome: outcome } : {}),
      ...(turn.thinking_text || steps.length ? { content: [
        { type: 'think', think: turn.thinking_text ?? '', leornian_steps: steps,
          leornian_key: `${snapshot.actor.id}:${turn.id}` },
        { type: 'text', text: turn.assistant_text ?? '' },
      ] } : {}),
      createdAt: turn.completed_at ?? steps.at(-1)?.completed_at ?? turn.created_at,
      updatedAt: turn.completed_at ?? steps.at(-1)?.completed_at ?? turn.created_at };
    parentMessageId = assistant.messageId;
    return automatic ? [...stages, assistant] : [user, ...stages, assistant];
  });
}
