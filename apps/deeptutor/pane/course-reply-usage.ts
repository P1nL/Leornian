import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import type { components } from "@leornian/api-contracts";
import { NativeApiError, nativeRequest } from "../../librechat/native-client.mjs";
import { courseUsageByTurn, readCourseCallPages } from "./course-usage-summary";

type Schema = components["schemas"];
type Call = Schema["CourseCallUsage"];

export function useCourseReplyUsage(snapshot: Schema["Snapshot"], conversationId: string, enabled: boolean) {
  const runs = snapshot.runs.filter(run => run.conversation_id === conversationId);
  const finished = runs.find(run => run.completed_at);
  const { data: receipts } = useQuery(
    ["course-reply-usage", snapshot.actor.id, conversationId, finished?.completed_at],
    ({ signal }) => {
      const path = `/v1/conversations/${conversationId}/usage`;
      return readCourseCallPages(async (before): Promise<Call[]> => {
        try {
          return await nativeRequest(`${path}/calls${before ? `?before=${before}` : ""}`, { signal });
        } catch (error) {
          if (before || !(error instanceof NativeApiError) || error.status !== 404) throw error;
          return nativeRequest(path, { signal });
        }
      });
    },
    { enabled, staleTime: Infinity },
  );
  return useMemo(() => courseUsageByTurn(receipts ?? { calls: [], complete: true },
    snapshot.runs.filter(run => run.conversation_id === conversationId)), [receipts, snapshot.runs, conversationId]);
}
