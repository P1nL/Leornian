import json
from copy import deepcopy
from datetime import datetime

from leornian.agent_runtime.context_compaction import (
    CONTEXT_PREFIX,
    COURSE_PREVIEW_CHARS,
    MEMORY_EXCERPT_FLOOR,
    SOFT,
    TARGET,
    encode,
)
from leornian.agent_runtime.course_events import (
    _activity_evidence,
    _compact_unobserved_assessment,
    _event_context,
    _project_events,
    _published_course_header,
    _refer_to_transcript,
    _teaching_events,
    compact_plain_turn,
    compact_turn_controls,
    compact_turn_selection,
    stable_course_facts,
)
from leornian.agent_runtime.course_layouts import (
    COURSE_BASELINE_RULE,
    DEMAND_PLAN_RULE,
    EVENT_FOCUS_RULE,
    EVENT_RULE,
    HELP_SOURCE_RULE,
    LEARNER_EXCERPTS_RULE,
    NODE_OBJECTIVE_RULE,
    NODE_REFERENCE_RULE,
    PICKS_RULE,
    PLAIN_TURN_RULE,
    PUBLISHED_HISTORY_RULE,
    SELECTION_RULE,
    SESSION_REFERENCE_RULE,
    SESSION_UPDATE_RULE,
    SHARED_SOURCES_RULE,
    SPLIT_EXCERPTS_RULE,
    STABLE_FACTS_RULE,
    STATE_RULE,
    TEXT_HANDOFF_RULE,
)
from leornian.agent_runtime.course_snapshot import _canonical, _snapshot_request, ordered
from leornian.agent_runtime.policies import estimate_tokens


def defer_learner_excerpts(history, *, split=False, goal=None):
    """Keep budget-dependent excerpts after the append-only history, using this request only."""
    stated = history.get("learner_stated")
    if not isinstance(stated, dict):
        return
    motivation = goal.get("motivation") if isinstance(goal, dict) else None
    groups, suffixes = {}, {}
    for key, fact in stated.get("facts", {}).items():
        if not isinstance(fact, dict) or not fact.get("source_turn_id"):
            continue
        for field in ("value", "source_quote"):
            excerpt = fact.get(field)
            if (not isinstance(excerpt, dict)
                    or excerpt.get("original_length", 0) <= MEMORY_EXCERPT_FLOOR):
                continue
            if split:
                text = excerpt["text"]
                if (excerpt["start"] != 0 or excerpt["end"] != len(text)
                        or excerpt["truncated"] != (len(text) < excerpt["original_length"])):
                    continue
                excerpt = {name: value for name, value in excerpt.items()
                           if name not in {"end", "truncated"}}
                excerpt["text"] = text[:MEMORY_EXCERPT_FLOOR]
                # Only the fixed, visible head can reference the goal. A later budget cut
                # must not change the representation ahead of the transcript.
                if (field == "source_quote" and isinstance(motivation, str)
                        and len(motivation.encode()) > 24
                        and excerpt["text"].startswith(motivation)):
                    excerpt["after_motivation"] = excerpt.pop("text")[len(motivation):]
            identity = (fact["source_turn_id"], field, encode(excerpt))
            group = groups.setdefault(identity, {"keys": [], field: excerpt})
            group["keys"].append(key)
            if split and (suffix := text[MEMORY_EXCERPT_FLOOR:]):
                extension = suffixes.setdefault((identity, suffix), {"keys": [], field: suffix})
                extension["keys"].append(key)
            del fact[field]
    if split and groups:
        stated["excerpts"] = list(groups.values())
        if suffixes:
            for entry in suffixes.values():
                if len(entry["keys"]) == len(stated["facts"]):
                    del entry["keys"]
            history["learner_suffixes"] = list(suffixes.values())
    elif groups:
        history["learner_excerpts"] = list(groups.values())


def share_snapshot_sources(snapshot):
    workspace = snapshot.get("workspace")
    if workspace:
        environments = workspace.get("execution_environments")
        if environments:
            workspace["execution_environments"] = ordered(environments, ("recipes",))
        snapshot["workspace"] = ordered(workspace, ("example_run_surface",))
        snapshot = ordered(snapshot, last=("workspace", "node", "history"))
    stated = snapshot["history"].get("learner_stated")
    if not isinstance(stated, dict):
        return snapshot
    facts = stated.get("facts", {})
    sources = {}
    for key, fact in facts.items():
        if not isinstance(fact, dict) or not fact.get("source_turn_id"):
            continue
        quote = fact.get("source_quote")
        if isinstance(quote, dict) and quote.get("text"):
            sources.setdefault((fact["source_turn_id"], encode(quote)), []).append(key)
    for (turn, _), keys in sources.items():
        if len(keys) < 2:
            continue
        stated.setdefault("shared_sources", []).append({
            "keys": keys, "source_turn_id": turn, "source_quote": facts[keys[0]]["source_quote"],
        })
        for key in keys:
            del facts[key]["source_turn_id"], facts[key]["source_quote"]
    return snapshot


def course_baseline(snapshot, *, activity_prefix=False):
    workspace = snapshot.get("workspace", {})
    environments = workspace.get("execution_environments", {})
    curriculum = snapshot.get("node", {}).get("curriculum", {})
    identity = ("plan_id", "plan_revision")
    if (environments.get("plan_id") and type(environments.get("plan_revision")) is int
            and type(curriculum.get("plan_revision")) is int
            and "plan_from" not in environments
            and all(environments[key] == curriculum.get(key) for key in identity)):
        snapshot["workspace"] = {**workspace, "execution_environments": {
            **{key: value for key, value in environments.items() if key not in identity},
            "plan_from": "curriculum",
        }}
    history = snapshot["history"]
    events = history.get("events")
    if events and "change" in events[0]:
        change = events[0]["change"]
        initial = {key: value for key, value in change.items()
                   if key == "session" or key.startswith(("observations.", "workspace."))}
        if initial:
            # Without a curriculum reference, an opaque plan ID used to split the
            # common workspace from its initial state. Keep it in that same change.
            current = snapshot.get("workspace", {}).get("execution_environments", {})
            if (activity_prefix and current.get("plan_id") and "plan_revision" in current
                    and not any(f"workspace.execution_environments.{key}" in initial
                                for key in identity)):
                snapshot["workspace"] = {**workspace, "execution_environments": {
                    key: value for key, value in current.items() if key not in identity
                }}
                for key in identity:
                    initial[f"workspace.execution_environments.{key}"] = current[key]
            snapshot["initial_change"] = initial
            events[0]["change"] = {
                key: value for key, value in change.items() if key not in initial
            }
            if not events[0]["change"]:
                events.pop(0)
            snapshot = ordered(snapshot, last=("initial_change", "node", "history"))
    stated = history.get("learner_stated")
    if isinstance(stated, dict):
        for fact in (*stated.get("facts", {}).values(), *stated.get("shared_sources", [])):
            if not isinstance(fact, dict):
                continue
            for key in ("value", "source_quote"):
                excerpt = fact.get(key)
                if isinstance(excerpt, dict) and isinstance(text := excerpt.get("text"), str):
                    if excerpt == {"text": text, "start": 0, "end": len(text),
                                   "original_length": len(text), "truncated": False}:
                        fact[key] = {"full": text}
    return snapshot


def _reference_competencies(change, event_index, prior_nodes):
    """Only reuse full definitions still visible in this projection of this plan."""
    confirmed = change.get("confirmed_node") or {}
    current = confirmed.get("key")
    skills = confirmed.get("competencies")
    same_plan = (change.get("focus") or {}).get("plan_from") == "curriculum"
    nodes = change.get("node.curriculum.nodes")
    if nodes:
        projected = []
        for item in nodes:
            key = item.get("node_key")
            source, criteria = (None, None)
            if current and key == current:
                source, criteria = "confirmed_node", skills
            elif same_plan and key in prior_nodes:
                source, criteria = prior_nodes[key]
            if (criteria and item.get("competencies") == criteria
                    and "competencies_from" not in item):
                item = {**item, "competencies_from": source}
                del item["competencies"]
            projected.append(item)
        change["node.curriculum.nodes"] = projected
    if same_plan and current and skills:
        prior_nodes[current] = event_index, skills


def compact_session_references(snapshot, *, author, node_references=False):
    node = snapshot.get("node", {})
    goal = node.get("goal")
    history = snapshot["history"]
    stated = history.get("learner_stated")
    sources = stated.get("shared_sources") if isinstance(stated, dict) else None
    if sources and isinstance(goal, dict):
        motivation = goal.get("motivation")
        quote = sources[0]["source_quote"].get("full")
        if (isinstance(quote, str) and isinstance(motivation, str)
                and len(motivation.encode()) > 24 and quote.startswith(motivation)):
            # A pressure retry may select a different transcript. Keep its input intact.
            compact_goal = dict(goal)
            compact_goal["motivation_prefix_chars"] = len(compact_goal.pop("motivation"))
            snapshot["node"] = {**node, "goal": compact_goal}
    curriculum = node.get("curriculum") or {}
    prior_nodes = {}
    for event_index, event in enumerate(history.get("events", [])):
        change = event.get("change", {})
        if node_references:
            focus = change.get("focus") or {}
            if (focus.get("kind") == "node" and focus.get("plan_id")
                    and {"lesson_id", "assessment_receipt_id"} <= focus.keys()
                    and focus["plan_id"] == curriculum.get("plan_id")
                    and type(curriculum.get("plan_revision")) is int
                    and type(focus.get("expected_plan_revision")) is int
                    and focus["expected_plan_revision"] == curriculum.get("plan_revision")):
                compact = dict(focus)
                del compact["plan_id"], compact["expected_plan_revision"]
                compact["plan_from"] = "curriculum"
                for key in ("lesson_id", "assessment_receipt_id"):
                    if compact[key] is None:
                        del compact[key]
                change["focus"] = compact
            _reference_competencies(change, event_index, prior_nodes)
            demand = change.get("material_demand")
            if (demand and isinstance(goal, dict) and goal.get("id")
                    and demand.get("goal_id") == goal["id"]):
                change["material_demand"] = {**demand, "goal_from": "goal"}
                del change["material_demand"]["goal_id"]
        if not author:
            continue
        objective = (change.get("confirmed_node") or {}).get("objective")
        if not objective:
            continue
        plan = change.get("node_material_plan")
        if plan and plan.get("topics") == [objective]:
            compact_plan = dict(plan)
            del compact_plan["topics"]
            compact_plan["topics_from"] = "objective"
            change["node_material_plan"] = compact_plan
        demand = change.get("material_demand") or {}
        text = demand.get("goal_text")
        if isinstance(text, str) and text.startswith(objective):
            compact_demand = dict(demand)
            compact_demand["goal_text_suffix"] = compact_demand.pop("goal_text")[len(objective):]
            change["material_demand"] = compact_demand


class PublishedHistoryPrefix:
    """Send authorized published turns verbatim until the channel requires a new baseline."""

    def __init__(self, policy, *, shared_instructions=(), boundary=None, overflow=False,
                 compact_turn=False, stable_facts=False, focused_review=False,
                 split_excerpts=False, fact_review=False, verified_turn=False,
                 compact_selection=False, shared_sources=False, baseline=False,
                 session_prefix=False, compact_session=False, session_references=False,
                 node_references=False, stable_review=False, activity_prefix=False,
                 compact_receipt=False):
        self.policy = policy
        self.stable_review = stable_review
        self.activity_prefix = activity_prefix
        self.compact_receipt = compact_receipt
        self.compact_turn = compact_turn
        self.node_references = node_references
        self.session_references = session_references or node_references
        self.compact_session = compact_session or self.session_references
        self.session_prefix = session_prefix or self.session_references
        self.baseline = baseline or self.session_prefix
        self.shared_sources = shared_sources or self.baseline
        self.compact_selection = compact_selection or self.shared_sources
        self.verified_turn = verified_turn or self.compact_selection
        self.fact_review = fact_review or self.verified_turn
        self.split_excerpts = split_excerpts or self.fact_review
        self.focused_review = focused_review or self.split_excerpts
        self.stable_facts = stable_facts or self.focused_review
        self.shared_instructions = shared_instructions
        self.boundary = boundary
        self.overflow = overflow
        self.compaction = {}

    def __call__(self, request):
        messages = request["messages"]
        content = messages[1]["content"]
        author = content.startswith(CONTEXT_PREFIX)
        data = json.loads(content.removeprefix(CONTEXT_PREFIX))
        evidence = data if author else data["turn_evidence"]
        if self.compact_receipt:
            _activity_evidence(evidence)
        history = evidence.get("history", {})
        if "conversation_history" not in history:
            return request
        records = [_canonical(record) for record in history.pop("conversation_history")]
        states = history.pop("teaching_events", None)
        contexts = []
        rule = PUBLISHED_HISTORY_RULE
        if states is not None:
            rule += " " + EVENT_RULE
            if self.split_excerpts:
                rule += EVENT_FOCUS_RULE
            current = _event_context(evidence, author)
            if self.compact_turn:
                rule += STATE_RULE
                _project_events(evidence, current)
            context = {}
            for record in records:
                if record["turn_id"] in states:
                    context = _canonical(states[record["turn_id"]])
                    if not self.compact_turn:
                        context = {key: value for key, value in context.items() if "." not in key}
                    if not author:
                        context.pop("material_demand", None)
                        context.pop("node_material_plan", None)
                        context.pop("explicit_teaching_style.learner_confirmed", None)
                contexts.append(context)
            if self.compact_session:
                for state in [*contexts, current]:
                    demand = state.get("material_demand")
                    if isinstance(demand, dict):
                        demand = {
                            key: value for key, value in demand.items()
                            if value is not None and key not in {"consumer_ref", "created_at"}
                        }
                        focus = state.get("focus") or {}
                        if (demand.get("plan_id") and demand["plan_id"] == focus.get("plan_id")
                                and "plan_revision" in demand
                                and demand["plan_revision"] == focus.get("expected_plan_revision")
                                and demand.get("node_key") == focus.get("node_key")):
                            del demand["plan_id"], demand["plan_revision"]
                            demand["plan_from"] = "focus"
                        state["material_demand"] = demand
        _compact_unobserved_assessment(evidence)
        header = {}
        if not author:
            for key in ("kind", "teaching_turn_checks", "execution_environment_checks",
                        "example_run_checks", "scope_decision_rule",
                        "debug_preference_claim_checks"):
                if key in data:
                    header[key] = data.pop(key)
            if self.compact_turn and "finish_rule" in data:
                header["finish_rule"] = data.pop("finish_rule")
                repair = data.get("format_repair")
                aligned = self.verified_turn and isinstance(repair, dict) and (
                    "contract_checks" in repair
                )
                if (("format_repair" not in data or aligned)
                        and not any(key in data for key in ("operation_revision", "text_revision"))
                        and (evidence.get("turn_scope") or {}).get("surface") in {
                            "conversation", "quiet",
                        }):
                    if aligned:
                        repair["return_only"] = data["required_checks"]
                        data["required_checks"] = repair.pop("contract_checks")
                        data["format_repair"] = data.pop("format_repair")
                    for key in ("pacing_checks", "required_checks"):
                        if key in data:
                            header[key] = data.pop(key)
        header.update(_published_course_header(evidence))
        if states is not None and "example_run_surface" in evidence.get("workspace", {}):
            header.setdefault("workspace", {})["example_run_surface"] = _canonical(
                evidence["workspace"].pop("example_run_surface"),
            )

        system = messages[0]["content"]
        if self.stable_facts:
            system += STABLE_FACTS_RULE
        if self.focused_review:
            system += SPLIT_EXCERPTS_RULE if self.split_excerpts else LEARNER_EXCERPTS_RULE
        if self.fact_review and states is not None:
            system += PICKS_RULE if self.compact_selection else SELECTION_RULE
        if self.verified_turn and states is not None:
            system += PLAIN_TURN_RULE + ("" if author else TEXT_HANDOFF_RULE)
        if self.compact_selection and states is not None and not author:
            system += HELP_SOURCE_RULE
        if self.shared_sources:
            system += SHARED_SOURCES_RULE
        if self.baseline:
            system += COURSE_BASELINE_RULE
        if self.session_prefix and states is not None:
            system += SESSION_UPDATE_RULE
            if author and self.compact_session:
                system += DEMAND_PLAN_RULE
        if self.session_references:
            # Each role has its own tools. Preserve its existing prefix across upgrades.
            system += SESSION_REFERENCE_RULE
            if self.stable_review:
                system += (
                    " In excerpts, source_quote.after_motivation means the head text is "
                    "node.goal.motivation followed by that exact string, before any suffix."
                )
            if author and states is not None:
                system += NODE_OBJECTIVE_RULE
        if self.node_references and states is not None:
            system += NODE_REFERENCE_RULE

        def pack(cut, excerpts=True):
            history = {}
            if cut:
                history["compressed_prefix"] = {
                    "through_turn_id": records[cut - 1]["turn_id"], "turn_count": cut,
                    "recent_excerpts": [
                        {"turn_id": r["turn_id"],
                         "learner_excerpt": (r["learner_text"] or "")[:COURSE_PREVIEW_CHARS],
                         "tutor_excerpt": r["tutor_text"][:COURSE_PREVIEW_CHARS]}
                        for r in records[max(0, cut - 2):cut]
                    ] if excerpts else [],
                }
            retained = records[cut:]
            tail = deepcopy(data)
            evidence = tail if author else tail["turn_evidence"]
            selection = evidence["history"]
            observations = evidence.get("observations", {})
            if cut and (practice := observations.get("previous_practice")):
                visible = {record["turn_id"] for record in retained}
                if not {practice["source_turn_id"], practice["feedback_turn_id"]} <= visible:
                    del observations["previous_practice"]
            if cut and "node_examples" in observations:
                visible = {record["turn_id"] for record in retained}
                observations["node_examples"] = [
                    example for example in observations["node_examples"]
                    if "turn_id" not in example or example["turn_id"] in visible
                ]
            _refer_to_transcript(selection, retained, short_selections=True)
            if states is None:
                history["conversation_history"] = retained
            else:
                history["events"] = _teaching_events(
                    retained, contexts[cut:], current, selection,
                    tail.get("preceding_debug") if self.compact_turn else None,
                    inherit_focus=self.split_excerpts,
                    session_prefix=self.session_prefix,
                    compact_session=self.compact_session,
                )
                if self.fact_review:
                    compact_turn_selection(selection)
            snapshot = {**header, "history": history}
            if self.stable_facts:
                stable_course_facts(snapshot, tail, author=author)
            if self.focused_review:
                defer_learner_excerpts(
                    snapshot["history"], split=self.split_excerpts,
                    goal=snapshot.get("node", {}).get("goal")
                    if self.stable_review and self.session_references else None,
                )
            if self.shared_sources:
                snapshot = share_snapshot_sources(snapshot)
            if self.baseline:
                snapshot = course_baseline(snapshot, activity_prefix=self.activity_prefix)
            if self.session_references:
                compact_session_references(
                    snapshot, author=author, node_references=self.node_references,
                )
            if self.verified_turn and states is not None:
                compact_plain_turn(tail, author=author, keep_observations=self.stable_review)
                if cut and not author:
                    tail.pop("literal_facts", None)
            if self.compact_selection and states is not None:
                compact_turn_controls(tail, author=author)
            if self.session_prefix:
                current_facts = tail if author else tail["turn_evidence"]
                if current_facts.get("materials", {}).get("bound_materials"):
                    materials = current_facts["materials"]
                    current_facts["materials"] = ordered(
                        materials, first=("bound_materials", "material_citations"),
                    )
                    current_facts = ordered(current_facts, first=("materials",))
                    if author:
                        tail = current_facts
                    else:
                        tail["turn_evidence"] = current_facts
                        tail = ordered(tail, first=("turn_evidence",))
            return _snapshot_request(
                request, snapshot, tail, system=system,
                rule=rule, author=author,
                shared_instructions=self.shared_instructions,
            )

        cut = 0
        excerpts = True
        reason = "retained"
        if self.boundary:
            # This lookup returns only a former cutoff. Rebuild all excerpts from today's
            # authorized rows, even when a formerly visible source has been withdrawn.
            end = (datetime.fromisoformat(self.boundary["completed_at"]),
                   self.boundary["through_turn_id"])
            cut = sum((datetime.fromisoformat(r["completed_at"]), r["turn_id"]) <= end
                      for r in records)
            excerpts = self.boundary.get("excerpts", True)
        packed = pack(cut, excerpts)
        if self.policy:
            limit = self.policy["input_limit"]
            factor = self.policy.get("estimator_factor", 1.0)

            def size(wire):
                return estimate_tokens(wire) * factor
        else:
            limit = 64000

            def size(wire):
                return len(json.dumps(wire, ensure_ascii=False).encode())

        before = size(packed)
        if records and (self.overflow or before >= limit * SOFT):
            target = min(limit * TARGET, before * 0.8) if self.overflow else limit * TARGET
            low, high = cut + 1, len(records)
            while low < high:
                middle = (low + high) // 2
                if size(pack(middle, excerpts)) <= target:
                    high = middle
                else:
                    low = middle + 1
            candidate = pack(high, excerpts)
            candidate_size = size(candidate)
            # Cutting a very recent turn can expand its selected excerpts back into
            # full evidence. Compare the last two cuts before dropping the entire tail.
            if high == len(records):
                for keep in (1, 2):
                    position = len(records) - keep
                    if position <= cut:
                        break
                    recent = pack(position, excerpts)
                    recent_size = size(recent)
                    if recent_size <= candidate_size:
                        high, candidate, candidate_size = position, recent, recent_size
            if excerpts and (candidate_size > limit or self.overflow and candidate_size >= before):
                candidate = pack(high, False)
                use_excerpts = False
            else:
                use_excerpts = excerpts
            if size(candidate) < before:
                cut, packed, excerpts = high, candidate, use_excerpts
                reason = "overflow" if self.overflow else "pressure"
        if cut:
            self.compaction = {
                "through_turn_id": records[cut - 1]["turn_id"],
                "completed_at": records[cut - 1]["completed_at"],
                "reason": reason, "excerpts": excerpts,
            }
        return packed
