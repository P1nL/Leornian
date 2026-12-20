/** The same-origin course frame publishes its current controls on its own element.
 *  Commands stay bound to the actor, conversation and node that supplied them. */
export interface CourseEditor {
  value: string;
  change: (value: string) => void;
  submit: (value: string) => void;
  upload: (files: File[]) => void;
  disabled: boolean;
  sendDisabled: boolean;
  maxLength: number;
  stop?: { cancel: () => void; pending: boolean; label?: string };
}
export interface HostedEditor extends CourseEditor {
  accept: string;
  fileDescription: string;
  fileCount: number;
  modelControl: import("react").ReactNode;
}

export interface CourseOutline {
  planId?: string;
  revisionId: string;
  revision: number;
  document: Schema["PlanDocument"];
  request?: string;
  confirmed: boolean;
  currentNode: string | null;
  points: { id: string; name: string; status: "new" | "learning" | "mastered" }[];
}

export interface CourseSession {
  actorId: string;
  canSave: boolean;
  materialDemandId?: string;
  observeMaterial: (id: string, listener: (reading: MaterialReading) => void, live?: boolean) => () => void;
  readTranscript: (signal: AbortSignal) => Promise<{ role: "user" | "assistant"; content: string }[]>;
  tools: import("@/lib/session-activity").ToolUsage[];
}

export interface CourseStudy {
  key: string;
  conversation: string;
  assignedModel?: Schema["CourseModelSelection"] | null;
  selectedModel?: Schema["CourseModelSelection"] | null;
  selectModel?: (selection: Schema["CourseModelSelection"] | null) => void;
  refreshModels?: () => void;
  session: CourseSession | null;
  courses: { id: string; title: string }[];
  openConversation: (id: string) => void;
  outline: CourseOutline | null;
  found: boolean;
  followupHint: string;
  editor: CourseEditor;
  hasLocalMessage: boolean;
  submissionStatus?: "checking" | "reconnecting" | "unconfirmed";
  cancelError?: string;
  placeholder: string;
  status: string;
  notices: string[];
  attachments: { id: string; name: string; status: string }[];
  attachmentError: string;
  pacing: { identity: string; after: string | null; enabled: boolean; onExpire: () => void } | null;
  finishLabel: string;
  finishDisabled: boolean;
  finish: () => void;
  ended: boolean;
}

export type CourseHistoryPage = {
  cursor: number;
  limit: number;
  turns: Schema["Turn"][];
  more: boolean;
};

export type CourseReadCache = {
  actorId: string;
  snapshot?: Schema["Snapshot"];
  entries: Map<string, {
    key: readonly unknown[];
    data: Schema["BankNode"][] | Schema["Notification"][] | CourseHistoryPage;
  }>;
};

export type CourseSnapshot = Schema["Snapshot"];
export type CourseMaterialProgress = Schema["MaterialPreparationProgress"];
export type MaterialReading = { progress?: CourseMaterialProgress; unavailable: boolean };
export type CourseBankSlot = {
  element: HTMLElement;
  hash: string;
  open: (hash: string) => void;
};

export type CourseReplyPresentation = {
  scope: string;
  originScope?: string;
  actorId?: string;
  conversationId?: string;
  materialDemandId?: string;
  text: string;
  reasoning?: string;
  steps?: Schema["ThinkingStep"][];
  generating: boolean;
  label?: string;
  progress?: string;
  startedAt?: string;
  endedAt?: string;
  footer?: {
    target: HTMLElement;
    usage?: import("@/features/chat/messages/ReplyFooter").ReplyUsage;
  };
};

export type StudyFrame = HTMLIFrameElement & {
  coursePageReady?: string;
  courseStudy?: CourseStudy;
  routeConfirmationSlot?: { element: HTMLElement; actorId: string; conversationId: string };
  courseReplies?: Map<HTMLElement, CourseReplyPresentation>;
  courseReadCache?: CourseReadCache;
  publishSidebar?: (snapshot: CourseSnapshot | null, error: string) => void;
  retrySidebar?: () => void;
  syncTransfer?: (actorId: string, conversationId: string) => Promise<void>;
  bankSidebar?: CourseBankSlot;
};
export const studyEvent = "leornian:study";
export const coursePageEvent = "leornian:page-ready";
export const routeConfirmationEvent = "leornian:route-confirmation";
export const courseRepliesEvent = "leornian:course-replies";
export const bankSidebarEvent = "leornian:bank-sidebar";
import type { components } from "@leornian/api-contracts";

type Schema = components["schemas"];
