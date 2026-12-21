import { useState } from 'react';
import type { components } from '@leornian/api-contracts';
import { nativeRequest, nativeStore } from './native-client.mjs';
import { Notice } from './LearningUI';

type S = components['schemas'];
type Activity = S['ReviewActivity'];
const ratings = { again: '还需练习', good: '记得要点', easy: '回想顺利' } as const;

function Recall({ card, conversationId }: { card: S['ReviewCard']; conversationId: string }) {
  const [shown, show] = useState<Activity>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function act(rating?: keyof typeof ratings) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      let activity = shown;
      if (!activity) {
        const list: Activity[] = await nativeRequest(`/v1/review-activities?card_id=${card.id}`);
        activity = list.find(item => item.card_id === card.id && item.card_revision === card.revision &&
          (item.state === 'due' || item.state === 'presented' && item.conversation_id === conversationId));
        if (!activity) throw Error('复习安排已变化，请更新课程。');
      }
      if (!rating && activity.state === 'presented') {
        show(activity);
        return;
      }
      const key = crypto.randomUUID();
      const path = `/v1/review-activities/${activity.id}`;
      const next: Activity = await nativeStore.write(
        `${path}/${rating ? 'responses' : 'present'}`,
        rating ? { expected_revision: card.revision, rating }
          : { expected_card_revision: card.revision, conversation_id: conversationId },
        { key, lookup: `${path}/commands/${key}` },
      );
      show(next);
    } catch (e) { setError(e instanceof Error ? e.message : '请先核对这次复习记录。'); }
    finally { setBusy(false); }
  }
  return <div className="space-y-2 py-2">
    <p>{card.prompt}</p>
    {shown?.state === 'presented' ? <>
      <p className="demo-muted">自评只调整复习安排，独立成绩由考核确定。</p>
      <div className="flex flex-wrap gap-3">
        {(Object.keys(ratings) as (keyof typeof ratings)[]).map(key =>
          <button key={key} type="button" disabled={busy} onClick={() => void act(key)}>{ratings[key]}</button>)}
      </div>
    </> : <button type="button" disabled={busy} onClick={() => void act()}>回想后自评</button>}
    {error && <Notice>{error}</Notice>}
  </div>;
}

export function ReviewDue({ snapshot, conversation }: { snapshot: S['Snapshot']; conversation: S['Conversation'] }) {
  if (snapshot.gates?.some(gate => ['in_progress', 'submitted'].includes(gate.status))) return null;
  const due = snapshot.reviews?.filter(card => card.goal_id === conversation.goal_id &&
    card.status === 'scheduled' && card.due);
  if (!due?.length) return null;
  return <details className="my-3 text-sm">
    <summary className="cursor-pointer">到期复习 · {due.length}</summary>
    {due.map(card => <Recall key={`${card.id}:${card.revision}`} card={card} conversationId={conversation.id} />)}
  </details>;
}
