"""Assemble a checked node reply without giving a handoff repair ownership of its text."""

import json
import re
from copy import deepcopy
from itertools import pairwise
from typing import Literal

from pydantic import Field, ValidationError

from leornian.modules.tutor.interaction_contracts import (
    LearningReply,
    PacedLearningReply,
    ScopeChoiceError,
)
from leornian.modules.tutor.teaching_skills import ReportedHelp

INLINE_HANDOFFS = ("can_continue", "wait_for_reply", "by_scope", "finish_requested", "uncertain")


def expand_inline_handoff(choice, draft, *, reply_envelope=False):
    if not isinstance(choice, dict) or "handoff" not in choice:
        return
    handoff = choice.pop("handoff")
    if handoff not in INLINE_HANDOFFS or "finish_intent" in choice or "pacing" in draft:
        raise ScopeChoiceError("handoff", "Choose one handoff without finish_intent or pacing.")
    resume = choice.pop("resume_at", "")
    if not isinstance(resume, str) or len(resume) > 240:
        raise ScopeChoiceError("resume_at", "Use a breadcrumb of at most 240 characters.")
    if handoff in {"finish_requested", "uncertain"}:
        choice["finish_intent"] = handoff
        return
    choice["finish_intent"] = "continue"
    quiet_wait = (
        handoff == "wait_for_reply" and choice.get("surface") == "quiet"
        and not choice.get("wrap_up_request") and "interaction" not in draft
    )
    if handoff == "by_scope" or quiet_wait:
        if resume:
            draft["pacing"] = {"resume_at": resume}
        return
    if choice.get("surface", "conversation") != "conversation" or choice.get("wrap_up_request"):
        raise ScopeChoiceError("handoff", "Only ordinary conversation sets a non-closing handoff.")
    interaction = draft.get("interaction")
    if (reply_envelope and handoff == "can_continue" and isinstance(interaction, dict)
            and interaction.get("type") == "composer"):
        raise ScopeChoiceError(
            "handoff", "Omit interaction for an explanation. A composer question needs "
            "wait_for_reply, never can_continue.",
        )
    draft["pacing"] = {"next_step": handoff, "resume_at": resume}


class NodeTeachingDraft(PacedLearningReply):
    review_reason: Literal["conflicting_evidence", "complex_code", "uncertain"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


class SkillTeachingDraft(NodeTeachingDraft):
    reported_help: ReportedHelp | None = Field(default=None, exclude_if=lambda value: value is None)


def split_review_request(candidate, *, author_evidence=None):
    data = json.loads(candidate)
    reason = data.pop("review_reason", None)
    reported = data.pop("reported_help", None)
    if reported and author_evidence is not None:
        author_evidence["reported_help"] = reported
    if reason or reported:
        candidate = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return candidate, reason


class MissingHandoff(ValueError):
    def __init__(self, draft, fields, diagnostics=()):
        super().__init__("Complete the teaching decision fields: " + ", ".join(fields))
        self.draft = draft
        self.fields = fields
        self.diagnostics = list(diagnostics)

    def narrows(self, previous):
        return set(self.fields) != set(previous) and all(
            any(field == old or field.startswith(old + ".") for old in previous)
            for field in self.fields
        )


def pending_handoff(task):
    return next((issue for issue in task.get("issues", ()) if
                 issue.get("code") == "node_handoff_required" and "frozen_reply" in issue), None)


def unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("The reply contains duplicate fields.")
    return data


def inline_draft(content, *, recover_format=False, recover_text_prefix=False):
    try:
        draft = json.loads(content, object_pairs_hook=unique_fields)
    except json.JSONDecodeError as error:
        if not recover_format:
            raise
        if error.msg == "Extra data" and content[error.pos:].strip() == "}":
            # Parse the complete object again with the same duplicate-key rejection.
            draft = json.loads(content[:error.pos], object_pairs_hook=unique_fields)
        elif (recover_text_prefix and error.pos == 0 and content[:1].isalpha()
              and '","scope_choice":{' in content):
            # Recover only the opening of the text field. The observed text, closing
            # delimiters and ordinary handoff must already be present in the receipt.
            draft = json.loads('{"text":"' + content, object_pairs_hook=unique_fields)
            choice = draft.get("scope_choice")
            if (draft.keys() != {"text", "scope_choice"} or not isinstance(choice, dict)
                    or choice.keys() - {"handoff", "resume_at", "debug_context"}
                    or choice.get("handoff") != "wait_for_reply"
                    or "leornian-ui" in draft["text"]):
                raise
        else:
            raise
    if recover_format and isinstance(draft, dict) and "wrap_up_request" in draft:
        choice = draft.get("scope_choice")
        if isinstance(choice, dict) and choice.get("handoff") == "finish_requested":
            if "wrap_up_request" in choice:
                raise ValueError("The reply contains two finish quotes.")
            # check_finish still requires this exact quote in the latest learner message.
            choice["wrap_up_request"] = draft.pop("wrap_up_request")
    return draft


OPERATION_TARGET = "candidate.text.operation:"


def pending_operations(task):
    if task.get("issues"):
        repair = task["issues"][0].get("operation_repair")
        if repair and repair["candidate_call_id"] == str(task.get("candidate_call_id")):
            return repair
    return None


def pending_text_repair(task):
    if task.get("issues"):
        repair = task["issues"][0].get("text_repair")
        if repair and repair["candidate_call_id"] == str(task.get("candidate_call_id")):
            return repair
    return None


def removed_extra_paragraph(task, candidate):
    repair = pending_text_repair(task)
    if not repair or not set(repair["failed_checks"]) <= {
        "pacing_checks", "teaching_turn_checks", "teaching_intent",
    }:
        return None
    previous = json.loads(task["candidate"])
    revised = json.loads(candidate)
    original = previous.pop("text")
    kept = revised.pop("text")
    if (previous != revised or revised["interaction"]["type"] != "none"
            or not original.startswith(kept + "\n\n") or "```" in original):
        return None
    return {**repair, "removed_suffix": original[len(kept):]}


def stalled_text_revision(task, issues):
    if task["repair_strategy"] != "redesign" or task["revision"] < 3:
        return False

    def defects(items):
        return {(item["code"], item["target_ref"], item["evidence_ref"]) for item in items
                if item.get("target_ref") == "candidate.text" and item.get("evidence_ref")}

    repeated = defects(issues)
    text = json.loads(task["candidate"])["text"]
    return bool(repeated and repeated == defects(task["issues"])
                and len(repeated) == len(issues) == len(task["issues"])
                and all(quote in text for _, _, quote in repeated))


def reply_contract(scope, text_repair, *, explicit_pacing=False):
    if not scope:
        return "Return scope_choice and text together; add pacing only for ordinary conversation."
    if text_repair:
        return 'Replace only the reply text: {"text":"…"}. All other fields are locked.'
    if scope_sets_handoff(scope, v2=True):
        return 'Return {"text":"…"} only. The host supplies the handoff.'
    if explicit_pacing:
        return (
            'Return {"text":"…","pacing":{"next_step":"wait_for_reply","resume_at":"…"}}. '
            'Use can_continue if more teaching is needed now. Include interaction only for '
            'a real question. The scope is settled. Omit scope_choice.'
        )
    return "Return text and pacing; interaction only for an actual question. No scope fields."


def _plain_explanation(pending, scope, admission, messages):
    """A disputed debug link can leave an ordinary answer unchanged for full review."""
    choice = pending["choice"]
    checked = admission.get("checked") or {}
    draft = pending["draft"]
    return (
        scope == {"surface": "conversation", "debug_context": {"relation": "unknown"}}
        and choice["surface"] == "conversation" and choice.get("finish_intent") == "continue"
        and choice["debug_context"]["relation"] == "continue"
        and admission["reasons"] == ["continued_problem_unconfirmed"]
        and not admission["memory_allowed"] and not admission["condition_confirmed"]
        and checked.get("relation") == "closed" and messages == [checked.get("relation_quote")]
        and not checked.get("preference_evidence")
        and not any(choice.get(key) for key in (
            "debug_help", "help_request", "matched_condition_id", "preference_evidence",
        ))
        and draft.keys() == {"text", "pacing"} and "leornian-ui" not in draft["text"]
    )


def reusable_draft(pending, scope, admission, *, messages=()):
    draft = pending.get("draft")
    choice = pending["choice"]
    actual = scope.get("debug_help") or {}
    if (not draft
            or scope["surface"] not in {"quiet", "conversation"}
            or choice.get("debug_default_change") or actual.get("set_default")
            or admission["default_allowed"]
            or "condition_match_unconfirmed" in admission["reasons"]
            or choice.get("wrap_up_request") or choice.get("practice_choice")):
        return False
    if (not admission["relation_confirmed"]
            or choice["debug_context"]["relation"] != scope["debug_context"]["relation"]):
        if not _plain_explanation(pending, scope, admission, messages):
            return False
    request = choice.get("help_request") or {}
    mode = request.get("mode") or (choice.get("debug_help") or {}).get("fallback")
    if choice["surface"] != scope["surface"] and not (
        choice["surface"] == "conversation" and scope["surface"] == "quiet"
        and request.get("mode") == "hint" and draft.keys() == {"text"}
    ):
        return False
    interaction = draft.get("interaction", {})
    pacing = draft.get("pacing", {})
    return (
        mode == actual.get("mode")
        and (not request or request["quote"] == actual.get("quote"))
        and isinstance(interaction, dict) and interaction.get("type", "none") == "none"
        and isinstance(pacing, dict) and not pacing.get("check_topic")
        and pacing.get("next_step", "wait_for_reply") == "wait_for_reply"
    )


def operation_quotes(candidate, issues):
    if not issues or not all(issue["target_ref"].startswith(OPERATION_TARGET) for issue in issues):
        return []
    try:
        reply = json.loads(candidate)
    except (TypeError, ValueError):
        return []
    if not isinstance(reply, dict) or not isinstance(text := reply.get("text"), str):
        return []
    quotes = {issue["target_ref"][len(OPERATION_TARGET):] for issue in issues}
    if any(not quote.strip() or text.find(quote) < 0 or text.find(quote) != text.rfind(quote)
           for quote in quotes):
        return []
    ordered = sorted(quotes, key=text.index)
    if any(text.index(first) + len(first) > text.index(second)
           for first, second in pairwise(ordered)):
        return []
    return ordered


def revise_operations(candidate, quotes, content):
    replacements = json.loads(content, object_pairs_hook=unique_fields)
    if (not isinstance(replacements, dict) or replacements.keys() != set(quotes)
        or not all(isinstance(value, str) for value in replacements.values())):
        raise ValueError("Return one replacement string per exact operation quote.")
    reply = json.loads(candidate)
    text = original = reply["text"]
    for quote in reversed(quotes):
        start = original.index(quote)
        text = text[:start] + replacements[quote] + text[start + len(quote):]
    return assemble({**reply, "text": text}, paced="pacing" in reply), replacements


def scope_sets_handoff(scope, *, v2):
    return bool(scope.get("wrap_up_request")) or scope.get("surface") == "quiet" or (
        v2 and scope.get("surface") == "conversation"
        and (scope.get("debug_help") or {}).get("mode") == "example"
    )


def assemble(draft, *, paced, required_handle=None, scope=None, scope_v2=False, adaptive=False,
             skill=False):
    data = deepcopy(draft)
    if required_handle:
        data.setdefault("interaction", {"type": "artifact", "exact_handle": required_handle})
    if scope:
        # The author owns the text. The separately decided scope owns preference evidence
        # and the handoff for a turn that gives the learner the floor.
        data.pop("debug_help", None)
        if scope.get("debug_help"):
            data["debug_help"] = scope["debug_help"]
        pacing = data.get("pacing")
        if isinstance(pacing, dict):
            pacing.pop("practice_choice", None)
        if scope_sets_handoff(scope, v2=scope_v2):
            data["pacing"] = {"next_step": "wrap_up", "resume_at": ""} if scope.get(
                "wrap_up_request",
            ) else {
                "resume_at": pacing.get("resume_at", "") if isinstance(pacing, dict) else "",
                "next_step": "wait_for_reply",
            }
            data["interaction"] = {"type": "none"}
        elif scope["surface"] != "activity":
            data.setdefault("interaction", {"type": "none"})
            interaction = data["interaction"]
            if (isinstance(interaction, dict) and interaction.get("type") == "artifact") or (
                scope["surface"] == "conversation"
                and isinstance(pacing, dict) and pacing.get("next_step") == "wait_for_action"
            ):
                raise ValueError("The decided scope does not allow a new activity or action.")
    interaction = data.get("interaction")
    pacing = data.get("pacing")
    if isinstance(interaction, dict):
        kind = interaction.get("type")
        if kind == "artifact":
            interaction.setdefault("intent", "introduce_only")
        step = {"artifact": "wait_for_action", "composer": "wait_for_reply"}.get(kind) if (
            isinstance(kind, str)
        ) else None
        if paced and step and "pacing" not in data:
            pacing = data["pacing"] = {}
        if paced and step and isinstance(pacing, dict):
            pacing.setdefault("next_step", step)
    if paced and isinstance(pacing, dict):
        if scope and scope.get("practice_choice"):
            pacing["practice_choice"] = scope["practice_choice"]
        if pacing.get("next_step") in ("can_continue", "wrap_up"):
            data.setdefault("interaction", {"type": "none"})
        if pacing.get("next_step") == "wrap_up":
            pacing.setdefault("resume_at", "")
    contract = (NodeTeachingDraft if adaptive else PacedLearningReply) if paced else LearningReply
    if skill:
        contract = SkillTeachingDraft
    try:
        validated = contract.model_validate_json(json.dumps(data), strict=True)
        return validated.model_copy(update={"text": data["text"]}).model_dump_json()
    except ValidationError as error:
        diagnostics = []
        for item in error.errors(include_input=False, include_url=False):
            path = item["loc"]
            if (not path or path[0] not in {"interaction", "pacing"}
                or item["type"] == "extra_forbidden"):
                raise
            if len(path) > 1 and path[0] == "interaction" and path[1] in {
                "none", "artifact", "composer",
            }:
                path = ("interaction", *path[2:])
            parent = data
            for name in path[:-1]:
                parent = parent[name]
            parent.pop(path[-1], None)
            diagnostics.append({"type": item["type"], "path": list(path), "message": item["msg"]})
        fields = [".".join(issue["path"]) for issue in diagnostics]
        raise MissingHandoff(data, fields, diagnostics) from error


def merge_handoff(issue, content):
    patch = json.loads(content, object_pairs_hook=unique_fields)
    if not isinstance(patch, dict) or set(patch) != set(issue["missing_fields"]):
        raise ValueError("Return exactly the requested handoff fields, without text.")
    result = deepcopy(issue["frozen_reply"])
    for path, value in patch.items():
        parent = result
        *parents, key = path.split(".")
        for name in parents:
            parent = parent[name]
        if key in parent or path.split(".")[0] not in {"interaction", "pacing"}:
            raise ValueError("A handoff patch cannot replace a supplied field.")
        parent[key] = value
    return result


def node_candidate(task, content):
    paced = bool(task["context_manifest"].get("node_pacing"))
    required_handle = task["context_manifest"].get("required_learning_handle")
    options = {"paced": paced, "required_handle": required_handle,
               "scope": task["context_manifest"].get("turn_scope"),
               "scope_v2": task["context_manifest"].get("turn_scope_v2", False),
               "skill": bool(task["context_manifest"].get("teaching_skill")),
               "adaptive": task["context_manifest"].get("node_routing_v1", False)}
    issue = pending_handoff(task)
    if issue:
        return assemble(merge_handoff(issue, content), **options)
    text = content.strip()
    fenced = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", text, re.S | re.I)
    if pending_text_repair(task):
        if fenced and task["context_manifest"].get("course_literal_guard"):
            content = fenced[1]
        patch = json.loads(content, object_pairs_hook=unique_fields)
        if not isinstance(patch, dict) or patch.keys() != {"text"}:
            raise ValueError("A text repair may replace only text.")
        return assemble({**json.loads(task["candidate"]), **patch}, **options)
    if not text:
        raise ValueError("The learner-facing explanation is missing.")
    try:
        data = json.loads(fenced[1] if fenced else text, object_pairs_hook=unique_fields)
    except json.JSONDecodeError:
        data = None
    if (task["context_manifest"].get("text_delivery_v2") and options["scope"]
            and options["scope"]["surface"] in {"quiet", "conversation"}
            and isinstance(data, dict)):
        if not data.keys() & {"text", "fragment"}:
            raise ValueError("Expected the answer, not another scope decision.")
        # A continued author may still put an ordinary text handoff in the inline envelope.
        # Recover only pacing. The admitted scope retains all decisions and preferences.
        inline = data.get("scope_choice")
        if (task["context_manifest"].get("course_node_references")
                and not scope_sets_handoff(options["scope"], v2=options["scope_v2"])
                and "text" in data and "pacing" not in data and isinstance(inline, dict)
                and inline.get("handoff") in ("wait_for_reply", "can_continue")):
            try:
                expand_inline_handoff(dict(inline), data, reply_envelope=True)
            except ScopeChoiceError:
                pass  # Conflicting fields still require a valid handoff.
        for key in ("scope_choice", "turn_scope", "surface", "debug_context", "observation",
                    "help_request", "debug_default_change", "preference_evidence",
                    "matched_condition_id", "practice_choice", "wrap_up_request"):
            data.pop(key, None)
        if task["context_manifest"].get("node_delivery_v3"):
            data.pop("finish_intent", None)
            pacing = data.get("pacing")
            if (not options["scope"].get("wrap_up_request") and isinstance(pacing, dict)
                    and pacing.get("next_step") == "wrap_up"):
                data["pacing"] = {"next_step": "wait_for_reply", "resume_at": ""}
    if fenced and isinstance(data, dict) and data.keys() == {"text"} and not scope_sets_handoff(
        options["scope"] or {}, v2=options["scope_v2"],
    ):
        data = None
    if isinstance(data, dict) and data.keys() & {"fragment", "complete"}:
        if not {"fragment", "complete"} <= data.keys():
            raise ValueError("Incomplete fragment envelope.")
        part = data["fragment"]
        final_fields = {"pacing", "interaction", "debug_help"}
        if options["adaptive"]:
            final_fields.add("review_reason")
        if options["skill"]:
            final_fields.add("reported_help")
        if (type(data["complete"]) is not bool or not isinstance(part, dict)
            or set(part) != {"text"} or not isinstance(part["text"], str)
            or not part["text"].strip() or part in task["fragments"]
            or data.keys() - {"fragment", "complete"} - final_fields):
            raise ValueError("Invalid teaching fragment.")
        fragments = [*task["fragments"], part]
        if not data["complete"]:
            if data.keys() & final_fields:
                raise ValueError("Only the final fragment may choose a handoff.")
            return fragments
        text = "\n\n".join(item["text"] for item in fragments)
        data = {key: value for key, value in data.items() if key in final_fields}
        data["text"] = text
    elif task["fragments"]:
        raise ValueError("Finish the remaining text in an explicit final fragment.")
    if isinstance(data, dict) and data.keys() & {"text", "interaction", "pacing"}:
        return assemble(data, **options)
    if (task["context_manifest"].get("course_activity_focus")
            and (options["scope"] or {}).get("surface") == "activity"
            and isinstance(data, dict)
            and data.keys() & {"artifact", "activity_kind", "exact_handle", "definition",
                               "demo_components", "components", "command_key"}):
        # A proposed tool payload is not prose to freeze for handoff-only repair.
        raise ValueError("Use the activity tool or return a reply selecting a real handle.")
    decoder = json.JSONDecoder()
    for match in re.finditer(r'\{\s*"(?:text|interaction|pacing|fragment|complete)"\s*:', text):
        try:
            nested, _ = decoder.raw_decode(text, match.start())
        except ValueError:
            if match.start() == 0 or re.search(
                r'"(?:pacing|interaction)"\s*:', text[match.start():],
            ):
                raise ValueError("Malformed reply envelope; return one complete reply.") from None
            continue
        if isinstance(nested, dict) and (
            "text" in nested and nested.keys() & {"interaction", "pacing"}
            or {"fragment", "complete"} <= nested.keys()
        ):
            raise ValueError("Ambiguous reply envelope; revise the content as one complete reply.")
    if paced or required_handle:
        return assemble({"text": content}, **options)
    return content
