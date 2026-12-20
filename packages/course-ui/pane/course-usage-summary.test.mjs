import assert from "node:assert/strict";
import { test } from "node:test";
import { courseUsageByTurn, readCourseCallPages, summarizeCourseUsage } from "./course-usage-summary.ts";

test("uses per-call counts, mean TTFT and token-weighted generation speed", () => {
  const summary = summarizeCourseUsage([
    { tokens: { input: 100, output: 20, total: 120, reasoning: 6, cached_input: 40, cache_write: 0 },
      timing: { duration_seconds: 9, ttft_seconds: 1, generation_seconds: 2 } },
    { tokens: { input: 50, output: 100, total: 150, reasoning: 0, cached_input: 20, cache_write: 10 },
      timing: { duration_seconds: 12, ttft_seconds: 3, generation_seconds: 4 } },
    { tokens: { input: 50, output: 10, total: 60, cached_input: 10 },
      timing: { duration_seconds: 2 } },
  ]);
  assert.equal(summary.total_tokens, 330);
  assert.equal(summary.cache_hit_rate, 70 / 200);
  assert.equal(summary.cache_creation_input_tokens, 10);
  assert.equal(summary.cache_write_reported_calls, 2);
  assert.equal(summary.reasoning_tokens, 6);
  assert.equal(summary.duration_seconds, 23);
  assert.equal(summary.ttft_seconds, 2);
  assert.equal(summary.ttft_calls, 2);
  assert.equal(summary.tokens_per_second, 120 / 6);
});

test("does not turn missing receipts or old timing into zero", () => {
  const old = { tokens: { input: 200, output: 40 }, estimated_total: 240 };
  const summary = summarizeCourseUsage([old]);
  assert.equal(summary.total_tokens, 240);
  assert.equal(summary.reasoning_tokens, undefined);
  assert.equal(summary.cache_creation_input_tokens, undefined);
  assert.equal(summary.duration_seconds, undefined);
  assert.equal(summary.ttft_seconds, null);
  assert.equal(summary.tokens_per_second, null);
  assert.equal(summarizeCourseUsage([old, { tokens: {} }]).total_tokens, undefined);
  const zero = summarizeCourseUsage([{ tokens: { total: 2, reasoning: 0, cache_write: 0 } }]);
  assert.equal(zero.reasoning_tokens, 0);
  assert.equal(zero.cache_write_reported_calls, 1);
  assert.equal(zero.cache_creation_input_tokens, 0);
});

test("cache figures use provider input, not verdicts, tool refusals or receipt counts", () => {
  const author = { status: "result_recorded", tokens: { input: 800, cached_input: 600, uncached_input: 200 } };
  const review = { status: "result_recorded", review_verdict: "changes_required",
    tool_boundaries: { attempts: 3, denied: 2 }, tokens: { input: 200, cached_input: 100, uncached_input: 100 } };
  const summary = summarizeCourseUsage([author, review]);
  assert.equal(summary.cache_hit_rate, 0.7);
  assert.equal(summary.courseUncachedInput, 300);
  assert.equal(summary.total_tokens, undefined);
  assert.deepEqual(summary, summarizeCourseUsage([author, { ...review, review_verdict: "accepted", tool_boundaries: null }]));
  assert.equal(summarizeCourseUsage([author, { status: "unknown", tokens: {} }]).cache_hit_rate, null);
  assert.equal(summarizeCourseUsage([author, { status: "unknown", tokens: {} }]).courseUncachedInput, undefined);
  assert.equal(summarizeCourseUsage([{ tokens: { input: 8, cached_input: 3, uncached_input: 7 } }]).cache_hit_rate, null);
  assert.equal(summarizeCourseUsage([{ tokens: { input: 110, cached_input: 80, uncached_input: 20, cache_write: 10 } }]).cache_hit_rate, 80 / 110);
});

test("a guard stop without a dispatch contributes no tokens and appears once in session scope", () => {
  const first = { id: "before", turn_id: "a", created_at: "2026-12-01", error_code: "unauthorized" };
  const next = { id: "after", turn_id: "b", created_at: "2026-12-02", error_code: null };
  const calls = [{ call_id: "receipt", run_id: "after", turn_id: "b", status: "result_recorded", tokens: { total: 20 } }];
  const result = courseUsageByTurn({ calls, complete: true }, [first, next]);
  assert.deepEqual(result.get("a").turn.runStops, ["unauthorized"]);
  assert.equal(result.get("a").turn.courseCalls.length, 0);
  assert.equal(result.get("b").session().total_tokens, 20);
  assert.deepEqual(result.get("b").session().runStops, ["unauthorized"]);
  assert.deepEqual(result.get("b").turn.runStops, []);
});

test("pages complete turns across the 100-call boundary and limits session totals to the selected reply", async () => {
  const make = (index, turn, day) => ({ call_id: `call-${index}`, run_id: `run-${turn}`, turn_id: turn,
    run_created_at: `2026-12-0${day}T00:00:00Z`, tokens: { total: 2 }, status: "result_recorded" });
  const ordered = [make(0, "first", 1), ...Array.from({ length: 101 }, (_, index) => make(index + 1, "second", 2)),
    { ...make(102, "third", 3), tokens: {}, status: "unknown" }, { ...make(103, "third", 3), status: "not_sent" }];
  const recent = [...ordered].reverse();
  const requests = [];
  const result = await readCourseCallPages(async before => {
    requests.push(before);
    const start = before ? recent.findIndex(call => call.call_id === before) + 1 : 0;
    return recent.slice(start, start + 100);
  });
  assert.deepEqual(requests, [undefined, recent[99].call_id]);
  const usage = courseUsageByTurn(result, []);
  assert.equal(usage.get("first").session().total_tokens, 2);
  assert.deepEqual(usage.get("second").turn.courseCalls, ordered.slice(1, 102));
  assert.equal(usage.get("second").session().total_tokens, 204);
  assert.equal(usage.get("third").session().total_tokens, undefined);
  assert.deepEqual(usage.get("third").turn.courseCalls, [ordered[102]]);
});

test("a capped legacy response does not fabricate a complete session or a partial oldest turn", async () => {
  const rows = Array.from({ length: 100 }, (_, index) => ({
    run_id: index > 95 ? "old" : "new", call_id: `${index}`, tokens: { total: 4 }, status: "result_recorded",
  }));
  const result = await readCourseCallPages(async () => rows);
  const runs = ["new", "old"].map((id, index) => ({ id, turn_id: id, created_at: `2026-12-0${2 - index}T00:00:00Z` }));
  const usage = courseUsageByTurn(result, runs);
  assert.equal(usage.has("old"), false);
  assert.equal(usage.get("new").turn.total_tokens, 384);
  assert.equal(usage.get("new").session, undefined);
});
