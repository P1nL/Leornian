import { isNoteSession, masteryPathIdOf, readingWorkspaceIdOf } from "@/lib/mastery-session";
import type { SessionSummary } from "@/lib/session-api";
import { MASTERY_WORKSPACE_MODE } from "@/lib/workspace-mode";

export function homeConversationGroup(session: SessionSummary, readingCollections: ReadonlySet<string>) {
  const preferences = session.preferences;
  if (preferences?.archived || preferences?.parent_session_id || isNoteSession(session)) return null;

  const readingId = readingWorkspaceIdOf(session);
  if (readingId && readingCollections.has(readingId)) return null;
  if (masteryPathIdOf(session)) return "planned";
  if (preferences?.workspace_mode === MASTERY_WORKSPACE_MODE) return "planning";
  return "chat";
}
