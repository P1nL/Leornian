import type { components } from "@leornian/api-contracts";
import { routeNodes } from "../../librechat/learning-routes.mjs";
import type { CourseOutline } from "../web/leornian/study-contract";

type Schemas = components["schemas"];
const legacyRouteEnding = "\n\n请确认这份完整路线，或继续告诉我你希望调整的内容。确认后才开始学习。";

export function courseOutline(
  snapshot: Schemas["Snapshot"],
  plan: Schemas["LearningPlan"],
  conversationId: string,
  currentNode: string | null,
): CourseOutline {
  const revision = plan.latest;
  const confirmed = plan.active?.revision === revision.revision;
  const displayedPlan = confirmed ? plan : { ...plan, active: null };
  const currentPoint = confirmed ? currentNode : null;
  const passed = new Set((snapshot.node_progress ?? []).filter(result =>
    confirmed && result.plan_id === plan.id && result.plan_revision === revision.revision,
  ).map(result => result.node_key));

  return {
    planId: plan.id,
    revisionId: revision.id,
    revision: revision.revision,
    document: revision.document,
    request: snapshot.goals?.find(goal => goal.id === plan.goal_id)?.motivation.trim() || undefined,
    confirmed,
    currentNode: currentPoint,
    points: routeNodes(snapshot, displayedPlan, conversationId).map(node => ({
      id: node.key,
      name: node.title,
      status: passed.has(node.key) ? "mastered" :
        node.key === currentPoint || node.studied || node.ended ? "learning" : "new",
    })),
  };
}

export function courseReplyTurn(turn: Schemas["Turn"], plan: Schemas["LearningPlan"]) {
  const text = turn.assistant_text;
  if (!turn.completed_at || !turn.planning_requested || !text?.endsWith(legacyRouteEnding)) return turn;
  for (const revision of [plan.latest, plan.active]) {
    if (!revision || revision.predecessor_revision !== turn.plan_base_revision) continue;
    const { title, summary } = revision.document;
    const start = text.lastIndexOf(`\n\n## ${title}\n\n${summary}\n\n`);
    if (start > 0) return { ...turn, assistant_text: text.slice(0, start) };
  }
  return turn;
}
