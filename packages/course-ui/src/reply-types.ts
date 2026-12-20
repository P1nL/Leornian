import type { components } from '@leornian/api-contracts';

export type ReplyOutcome = {
  status: string;
  message: string;
  requiredInput?: string[];
  errorCode?: string;
};

export type ReplyPartsProps = {
  turnId: string;
  conversationId: string;
  actorId?: string;
  steps?: components['schemas']['ThinkingStep'][];
  replyId?: string;
  materialDemandId?: string | null;
  reasoning: string;
  text: string;
  generating: boolean;
  status?: string;
  outcome?: ReplyOutcome;
  startedAt?: string;
  endedAt?: string;
};
