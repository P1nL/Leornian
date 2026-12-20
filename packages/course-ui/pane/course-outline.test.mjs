import assert from "node:assert/strict";
import { test } from "node:test";
import { courseOutline, courseReplyTurn } from "./course-outline.ts";

const revision = (number, keys) => ({
  id: `route-${number}`,
  revision: number,
  predecessor_revision: number - 1,
  document: {
    title: `Route ${number}`,
    summary: `Summary ${number}`,
    nodes: keys.map(key => ({ key, title: `Node ${key}`, objective: `Learn ${key}` })),
  },
});
const completion = (node_key, plan_revision, plan_id = "plan") => ({ plan_id, plan_revision, node_key });
const snapshot = {
  goals: [{ id: "other", motivation: "Other request" }, { id: "goal", motivation: "Learn loops" }],
  conversations: [{ id: "course", studied_nodes: [completion("intro", 2), completion("current", 1)] }],
  turns: [],
  node_progress: [completion("intro", 2), completion("current", 1), completion("later", 2, "other-plan")],
};

test("shows the confirmed route and only its recorded concept progress", () => {
  const active = revision(2, ["intro", "current", "later"]);
  const outline = courseOutline(snapshot, {
    id: "plan",
    goal_id: "goal",
    active,
    latest: active,
  }, "course", "current");

  assert.equal(outline.planId, "plan");
  assert.equal(outline.revision, 2);
  assert.equal(outline.request, "Learn loops");
  assert.equal(outline.confirmed, true);
  assert.equal(outline.currentNode, "current");
  assert.deepEqual(outline.points, [
    { id: "intro", name: "Node intro", status: "mastered" },
    { id: "current", name: "Node current", status: "learning" },
    { id: "later", name: "Node later", status: "new" },
  ]);
});

test("previews a draft without marking progress", () => {
  const draft = revision(3, ["intro"]);
  const outline = courseOutline(snapshot, {
    id: "plan",
    active: revision(2, ["intro"]),
    latest: draft,
  }, "course", "intro");

  assert.equal(outline.confirmed, false);
  assert.equal(outline.revisionId, "route-3");
  assert.equal(outline.currentNode, null);
  assert.equal(outline.document, draft.document);
  assert.deepEqual(outline.points, [
    { id: "intro", name: "Node intro", status: "new" },
  ]);
});

test("keeps the exact introduction of a legacy reply when its saved route is in the panel", () => {
  const plan = { latest: revision(1, ["intro"]), active: null };
  const introduction = "## How this route is organized\n\nOne small project.";
  const turn = {
    assistant_text: `${introduction}\n\n## Route 1\n\nSummary 1\n\n### 1. Node intro\n\nLearn intro\n\n预计 30 分钟\n\n请确认这份完整路线，或继续告诉我你希望调整的内容。确认后才开始学习。`,
    planning_requested: true, completed_at: "2026-12-08", plan_base_revision: 0,
  };

  assert.equal(courseReplyTurn(turn, plan).assistant_text, introduction);
  const discussion = { ...turn, planning_requested: false };
  assert.equal(courseReplyTurn(discussion, plan), discussion);
  const fresh = { ...turn, assistant_text: introduction };
  assert.equal(courseReplyTurn(fresh, plan), fresh);
  assert.equal(courseReplyTurn(turn, { latest: revision(2, ["intro"]), active: null }), turn);
});
