import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ChatMessageList } from '@/features/chat/messages'
import type { StreamEvent } from '@/features/chat/model/protocol'
import { compactTracePreview } from '@/features/chat/trace/memory'
import { initI18n } from '@/i18n/init'

initI18n('en')

const preamble = 'I will check the course material.\n\n'
const teaching = 'Reducers accumulate values instead of overwriting history.'
const question = 'Which reducer keeps history?'

function event(
  type: StreamEvent['type'],
  metadata: Record<string, unknown>,
  content = '',
): StreamEvent {
  return {
    type, content, metadata, source: 'chat', stage: 'responding',
    session_id: 's1', turn_id: 't1', seq: 0, timestamp: 0,
  }
}

function lessonEvents(extraTool: boolean, legacyCard: boolean): StreamEvent[] {
  const payload = {
    question_id: 'q1', prompt: question, question_type: 'choice',
    objective: { id: 'kp1', name: 'Reducers' }, difficulty: 'medium', attempt: 1,
    options: [{ label: 'A', body: 'overwrite' }, { label: 'B', body: 'accumulate' }],
    allow_free_text: true,
  }
  return [
    event('content', { call_id: 'r1', call_kind: 'agent_loop_round' }, preamble),
    event('tool_call', { call_id: 'read', assistant_content_offset: preamble.length }, 'read_source'),
    event('tool_result', { call_id: 'read', assistant_content_offset: preamble.length }, 'Course material'),
    event('content', { call_id: 'r2', call_kind: 'agent_loop_round' }, teaching),
    event('progress', {
      call_id: 'r2', trace_kind: 'call_status', call_state: 'complete',
      call_role: 'narration', answer_visible: true,
    }),
    ...(extraTool ? [
      // A state update can share the teaching round with the quiz. It still
      // belongs in the trace; it must not hide the explanation above it.
      event('tool_call', { call_id: 'grade', label: 'Record mastery grade', assistant_content_offset: preamble.length + teaching.length }, 'mastery_grade'),
      event('tool_result', { call_id: 'grade', assistant_content_offset: preamble.length + teaching.length }, 'Recorded'),
    ] : []),
    event('tool_call', { call_id: 'quiz', tool_name: 'mastery_quiz' }, 'mastery_quiz'),
    event('tool_result', {
      tool_call_id: 'quiz', assistant_content_offset: preamble.length + teaching.length,
      tool_metadata: legacyCard
        ? { ask_user: { kind: 'mastery_question', questions: [{ id: 'q1', prompt: question }], mastery_question: payload } }
        : { mastery_question: payload },
    }),
  ]
}

function conversation(events: StreamEvent[], isStreaming: boolean) {
  return (

      <ChatMessageList
        messages={[{ id: 1, role: 'assistant', content: preamble + teaching, parentMessageId: null, events }]}
        isStreaming={isStreaming}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
      />

  )
}

describe('mastery teaching beside a question', () => {
  it.each([
    { extraTool: false, legacyCard: false },
    { extraTool: true, legacyCard: false },
    { extraTool: false, legacyCard: true },
  ])('keeps teaching visible through completion and reload: %j', async ({ extraTool, legacyCard }) => {
    const live = lessonEvents(extraTool, legacyCard)
    const { rerender } = render(conversation(live, true))
    const assertTeaching = async () => {
      const prose = screen.getByText(teaching)
      const card = await screen.findByText(question)
      expect(prose.closest('.dt-model-trace')).toBeNull()
      expect(prose).toBeVisible()
      expect(card.closest('[data-expand-state="closed"]')).toBeNull()
      expect(prose.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
      expect(screen.getAllByText(teaching)).toHaveLength(1)
    }
    await assertTeaching()

    const completed = [...live, event('done', { status: 'completed' })]
    rerender(conversation(completed, false))
    await assertTeaching()
    expect(screen.queryByText(preamble.trim())).toBeNull()
    const toggle = document.querySelector<HTMLButtonElement>('.dt-model-trace button[aria-expanded]')!
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)
    expect(screen.getByText(preamble.trim())).toBeVisible()
    if (extraTool) {
      const tools = screen.getByRole('button', { name: '2 tool calls' })
      expect(tools).toHaveAttribute('aria-expanded', 'false')
      fireEvent.click(tools)
      expect(screen.getByText('Record mastery grade')).toBeVisible()
    }
    fireEvent.click(toggle)

    // Reload serves semantic events plus saved prose, without content deltas.
    const preview = compactTracePreview(completed).events
    expect(preview.some((item) => item.type === 'content')).toBe(false)
    rerender(conversation(preview, false))
    await assertTeaching()
    expect(screen.queryByText(preamble.trim())).toBeNull()
    fireEvent.click(toggle)
    expect(screen.getByText(preamble.trim())).toBeVisible()
  })

  it('still folds commentary before an ordinary clarification card', () => {
    const events = lessonEvents(false, false)
    events[events.length - 1] = event('tool_result', {
      tool_call_id: 'quiz',
      tool_metadata: {
        ask_user: { questions: [{ id: 'q1', prompt: 'Which chapter should I check?' }] },
      },
    })
    render(conversation([...events, event('done', { status: 'completed' })], false))
    expect(screen.queryByText(teaching)).toBeNull()
    expect(screen.getByText('Which chapter should I check?')).toBeVisible()
    fireEvent.click(document.querySelector('.dt-model-trace button[aria-expanded]')!)
    expect(screen.getByText(teaching)).toBeVisible()
  })
})
