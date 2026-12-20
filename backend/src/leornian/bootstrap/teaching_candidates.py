import json
import re

from pydantic import ValidationError

from leornian.agent_runtime.gateway import ModelProtocolError
from leornian.bootstrap.material_consumers import manifest_citations
from leornian.bootstrap.node_turn_context import (
    reviewed_facts,
)
from leornian.modules.execution.environments import Environments
from leornian.modules.learning.contracts import (
    LessonDocument,
    LessonSection,
    PlanDocument,
    PlanNode,
)
from leornian.modules.learning.material_contracts import citation_key
from leornian.modules.tutor.artifact_contracts import ArtifactDocument, ArtifactSection
from leornian.modules.tutor.interaction_contracts import (
    LearningReply,
    PacedLearningReply,
    ScopeChoiceError,
)
from leornian.modules.tutor.node_reply import (
    MissingHandoff,
    expand_inline_handoff,
    node_candidate,
    pending_handoff,
    unique_fields,
)
from leornian.shared_kernel.errors import BusinessError


class LearningReplyFramingError(ValueError):
    """A known interactive reply needs transport correction, not a new preparation."""


class CandidateContractError(ValueError):
    def __init__(self, kind, path, message):
        super().__init__(message)
        self.diagnostic = {"type": kind, "path": path, "message": message}


class InvalidTurnScope(ModelProtocolError):
    def __init__(self, error, *, inline):
        super().__init__("invalid_turn_scope")
        prefix = ["scope_choice"] if inline else []
        if isinstance(error, ValidationError):
            self.diagnostics = [
                {"type": item["type"], "path": [*prefix, *item["loc"]], "message": item["msg"]}
                for item in error.errors(include_input=False, include_url=False)
            ]
        elif isinstance(error, ScopeChoiceError):
            self.diagnostics = [{
                "type": "scope_conflict", "path": prefix + error.path, "message": str(error),
            }]
        elif isinstance(error, json.JSONDecodeError):
            self.diagnostics = [{
                "type": "json_invalid", "path": [], "message": error.msg,
                "line": error.lineno, "column": error.colno,
            }]
        else:
            self.diagnostics = []


def _plain_candidate(task, content):
    if (
        task.get("context_manifest", {}).get("learning_interaction_contract") == 1
        and isinstance(content, str)
    ):
        # Mixed transport must be repaired by the author, never extracted for delivery.
        decoder = json.JSONDecoder()
        for match in re.finditer(r'\{\s*"(?:text|interaction)"\s*:', content):
            try:
                embedded, _ = decoder.raw_decode(content, match.start())
            except ValueError:
                if re.search(r'"interaction"\s*:', content[match.start():]):
                    raise LearningReplyFramingError(
                        "Return one complete LearningReply JSON with valid JSON syntax."
                    ) from None
                continue
            if isinstance(embedded, dict) and {"text", "interaction"} <= embedded.keys():
                raise LearningReplyFramingError(
                    "Return one complete LearningReply JSON, not an embedded envelope."
                )
    return content


def standalone_objectives(data):
    if not isinstance(data, dict) or data.get("curriculum") is not None:
        return
    nodes = data.get("nodes")
    if not isinstance(nodes, list):
        return
    for index, raw in enumerate(nodes):
        if not isinstance(raw, dict) or not raw.get("project_milestone"):
            continue
        try:
            node = PlanNode.model_validate_json(json.dumps(raw), strict=True)
        except ValidationError:
            continue
        if not node.objective.strip() or node.curriculum_chapters or (
            node.material_plan and node.material_plan.technologies
        ):
            continue
        objective = node.objective
        if node.project_milestone not in objective:
            objective += "\n" + node.project_milestone
        if len(objective) > 600:
            raise CandidateContractError(
                "standalone_objective_too_long", ["nodes", index, "project_milestone"],
                "Without curriculum, combine this outcome and objective within 600 "
                "characters in objective and omit project_milestone.",
            )
        nodes[index] = {**raw, "objective": objective, "project_milestone": None}


def candidate(task, content):
    if task["context_manifest"].get("route_discussion") == 1:
        from leornian.bootstrap.route_discussion import route_candidate
        from leornian.modules.tutor.route_requirements import RouteRequirements

        reply = route_candidate(task, content)
        RouteRequirements.validate_changes(
            task["context_manifest"].get("route_requirements"), reply.requirement_updates,
        )
        reply.rag_intent.validate_evidence(task["context_manifest"].get("route_requirements"))
        requested = task["context_manifest"].get("planning_requested", False)
        model_first = task["context_manifest"].get("planning_policy") == "model-first.v1"
        if reply.rag_intent.assumptions or (reply.route and reply.route.assumptions):
            raise ValueError("Use confirmed requirements; recommendations are not assumptions")
        if reply.ready_for_route and reply.missing_information:
            raise ValueError("Missing necessary information cannot be marked complete")
        facts = task["context_manifest"].get("route_requirements", {}).get(
            "learner_stated", {}
        )
        if reply.ready_for_route and not (
            facts.get("goal") or any(
                item.key == "goal" and item.value for item in reply.requirement_updates
            )
        ):
            raise ValueError("A complete requirement set needs an explicit learner goal")
        if reply.request_plan:
            latest = task["context_manifest"].get("route_requirements", {}).get(
                "learner_messages", []
            )
            if (
                not reply.ready_for_route or not reply.plan_request_quote
                or not latest or reply.plan_request_quote not in latest[-1]["text"]
            ):
                raise ValueError(
                    "Starting a plan needs complete information and a learner quote"
                )
        if reply.route is not None and not requested:
            raise ValueError(
                "Finish discussion first; only a learner-requested task makes a plan"
            )
        if requested and reply.route is None and not reply.material_gaps:
            raise CandidateContractError(
                "missing_route_or_material_gaps", ["route"],
                "Return the requested route or name the exact missing evidence topics"
            )
        if requested and reply.route is not None and reply.material_gaps and not model_first:
            raise CandidateContractError(
                "route_with_blocking_material_gaps", ["material_gaps"],
                "Missing required planning evidence needs route=null and concrete "
                "material_gaps; otherwise return the complete route with material_gaps=[]",
            )
        if reply.route:
            if task["context_manifest"].get("competency_catalog_version") and (
                reply.route.curriculum and reply.route.curriculum.learning_design
            ):
                for index, node in enumerate(reply.route.nodes):
                    if any(not skill.definition_id for skill in node.competencies):
                        raise CandidateContractError(
                            "missing_competency_definition",
                            ["route", "nodes", index, "competencies"],
                            "Give each competency a catalog or local.* definition_id and "
                            "definition_version string '1'.",
                        )
            if task["context_manifest"].get("learning_design_required") and (
                not reply.route.curriculum or not reply.route.curriculum.learning_design
            ):
                raise CandidateContractError(
                    "missing_learning_design", ["route", "curriculum", "learning_design"],
                    "Retain the learning design and node competencies on revision.",
                )
            manifest = {k: v for k, v in task["context_manifest"].items()
                        if k != "route_discussion"}
            candidate(
                {**task, "context_manifest": manifest}, reply.route.model_dump_json(),
            )
        return reply.model_dump_json()
    if task["kind"] == "teaching":
        if task["context_manifest"].get("node_turn_contract") == 1:
            return node_candidate(task, content)
        paced = task["context_manifest"].get("node_pacing", False)
        contract = PacedLearningReply if paced else LearningReply
        try:
            envelope = json.loads(content)
        except (ValueError, TypeError):
            if paced:
                raise LearningReplyFramingError("Missing paced reply envelope.") from None
            return _plain_candidate(task, content)
        if isinstance(envelope, dict) and "fragment" in envelope and "complete" in envelope:
            part = envelope["fragment"]
            if (
                type(envelope["complete"]) is not bool
                or not isinstance(part, dict)
                or not isinstance(part.get("text"), str)
                or not part["text"].strip()
                or part in task["fragments"]
            ):
                raise ValueError("Teaching fragment made no valid progress")
            fragments = task["fragments"] + [part]
            if "interaction" in envelope:
                if (
                    not envelope["complete"]
                    or task["context_manifest"].get("learning_interaction_contract") != 1
                ):
                    raise ValueError("An interaction requires a permitted final fragment")
                return contract.model_validate_json(json.dumps({
                    "text": "\n\n".join(p["text"] for p in fragments),
                    "interaction": envelope["interaction"],
                    **({"pacing": envelope.get("pacing")} if paced else {}),
                }), strict=True).model_dump_json()
            if paced and envelope["complete"]:
                raise LearningReplyFramingError("Final fragment needs interaction and pacing.")
            return (
                _plain_candidate(
                    task, "\n\n".join(p["text"] for p in fragments),
                ) if envelope["complete"] else fragments
            )
        if isinstance(envelope, dict) and "interaction" in envelope:
            if task["context_manifest"].get("learning_interaction_contract") != 1:
                raise ValueError("This frozen role cannot select interactions")
            reply = contract.model_validate_json(content, strict=True)
            return reply.model_dump_json()
        if paced:
            raise LearningReplyFramingError("Return text, interaction and pacing.")
        return content
    data = json.loads(content)
    if isinstance(data, dict) and data.get("needs_input"):
        questions = data["needs_input"]
        if not isinstance(questions, list) or not all(
            isinstance(q, str) and q.strip() for q in questions
        ):
            raise ValueError("Invalid clarification")
        raise BusinessError("precondition_failed", "\n".join(questions))
    if isinstance(data, dict) and "fragment" in data:
        part = data["fragment"]
        key, cls = (
            ("nodes", PlanNode)
            if task["kind"] == "planning"
            else ("sections", ArtifactSection if task["kind"] == "artifact" else LessonSection)
        )
        if type(data.get("complete")) is not bool or not isinstance(part, dict):
            raise ValueError("Invalid fragment envelope")
        if not isinstance(part.get(key), list) or not part[key] or part in task["fragments"]:
            raise ValueError("Fragment made no valid progress")
        # Validate blocks now; whole-graph dependencies are checked after assembly.
        for block in part[key]:
            cls.model_validate_json(json.dumps(block), strict=True)
        fragments = task["fragments"] + [part]
        if not data["complete"]:
            return fragments
        data = {**fragments[0], key: [item for p in fragments for item in p[key]]}
        if task["kind"] == "lesson":
            data["recall_prompts"] = [q for p in fragments for q in p.get("recall_prompts", [])]
    cls = (
        PlanDocument
        if task["kind"] == "planning"
        else ArtifactDocument
        if task["kind"] == "artifact"
        else LessonDocument
    )
    if task["kind"] == "planning" and not task["context_manifest"].get("planning_policy"):
        standalone_objectives(data)
    document = cls.model_validate_json(json.dumps(data), strict=True)
    if task["kind"] == "planning":
        try:
            Environments.route_requirements(
                document.environment_recipes, document.environment_dependencies,
            )
        except BusinessError as error:
            raise ValueError("Use maintained route environment recipes") from error
    allowed = {
        (ref["source_id"], ref["revision"])
        for ref in task["context_manifest"].get("sources", [])
    }
    blocks = document.nodes if task["kind"] == "planning" else document.sections
    used = {(str(ref.source_id), ref.revision) for block in blocks for ref in block.source_refs}
    supplied = {
        citation_key(c) for c in manifest_citations(
            task["context_manifest"], purpose=task["kind"]
        )
    } if task["kind"] in {"planning", "lesson"} else set()
    cited = {
        citation_key(c) for block in blocks
        for c in getattr(block, "material_citations", [])
    }
    if task["kind"] == "planning" and document.curriculum:
        cited.update(
            citation_key(c)
            for text in document.curriculum.texts for c in text.material_citations
        )
    require_evidence = task["context_manifest"].get("planning_policy") != "model-first.v1"
    if not used <= allowed or not cited <= supplied or (
        require_evidence and (allowed or supplied) and not (used or cited)
    ):
        raise ValueError("Candidate cites unsupported source versions")
    if not (allowed or supplied) and task["kind"] == "planning" and not (
        document.assumptions or (
            task["context_manifest"].get("planning_requested")
            and task["context_manifest"].get("route_requirements", {}).get("learner_stated")
        )
    ):
        raise ValueError("Unsourced plan must explicitly state its assumptions")
    return document.model_dump_json()


def candidate_diagnostics(task, content):
    """Diagnose a recorded final answer using the same deterministic candidate checks."""
    try:
        manifest = task["context_manifest"]
        surface = (manifest.get("turn_scope") or {}).get("surface")
        if (manifest.get("course_reply_envelope") and not pending_handoff(task)
                and (manifest.get("inline_scope") or surface in {"conversation", "quiet"})
                and isinstance(content, str) and content.lstrip().startswith("{")):
            draft = json.loads(content, object_pairs_hook=unique_fields)
            if ("fragment" not in draft
                    and (not isinstance(draft.get("text"), str) or not draft["text"].strip())):
                return [{
                    "type": "missing" if "text" not in draft else "invalid_text",
                    "path": ["text"], "message": "Write the nonempty learner-facing answer.",
                }]
            if manifest.get("inline_scope") and "scope_choice" in draft:
                choice = draft.pop("scope_choice")
                expand_inline_handoff(choice, draft, reply_envelope=True)
                content = json.dumps(draft, ensure_ascii=False)
        candidate(task, content)
    except MissingHandoff as error:
        return error.diagnostics
    except CandidateContractError as error:
        return [error.diagnostic]
    except (ValidationError, json.JSONDecodeError) as error:
        try:
            json.loads(content)
        except json.JSONDecodeError as syntax:
            diagnostics = [{
                "type": "json_invalid", "path": [], "message": syntax.msg,
                "line": syntax.lineno, "column": syntax.colno, "position": syntax.pos,
            }]
            if (
                task["context_manifest"].get("planning_policy") == "model-first.v1"
                and syntax.pos == len(content.rstrip())
            ):
                # Probe the observed missing-closure shape for diagnostics only.
                # The original candidate still fails; no fields are moved or accepted.
                try:
                    probe = json.loads(content + "}")
                except ValueError:
                    probe = None
                if isinstance(probe, dict) and isinstance(probe.get("route"), dict):
                    from leornian.bootstrap.route_discussion import RouteDiscussionReply

                    misplaced = sorted(
                        (set(RouteDiscussionReply.model_fields) - {"route", "text"})
                        & set(probe["route"])
                    )
                    if misplaced:
                        diagnostics.append({
                            "type": "route_envelope_nesting",
                            "path": ["route", misplaced[0]],
                            "message": (
                                "Close the route object before outer reply fields: "
                                + ", ".join(misplaced)
                                + ". Write these fields before route, and route LAST."
                            ),
                        })
            return diagnostics
        if isinstance(error, ValidationError):
            return [
                {"type": item["type"], "path": list(item["loc"]), "message": item["msg"]}
                for item in error.errors(include_input=False, include_url=False)
            ]
        raise
    except (ValueError, TypeError, KeyError) as error:
        return [{"type": "candidate_contract", "path": [], "message": str(error)}]
    return []


def diagnostic_keys(diagnostics):
    # Positions, array indexes and phrasing must not manufacture repair progress.
    return sorted(json.dumps([
        issue["type"],
        ["[]" if isinstance(part, int) else part for part in issue["path"]],
        issue["message"] if issue["type"] == "candidate_contract" else None,
    ], ensure_ascii=False, separators=(",", ":")) for issue in diagnostics)


def request_handoff(store, task, runs, call, missing):
    locked = pending_handoff(task)
    review_issues = locked.get("prior_issues", []) if locked else [
        {key: item[key] for key in ("code", "target_ref", "evidence_ref", "repair_instruction")}
        for item in task["issues"]
        if {"code", "target_ref", "evidence_ref", "repair_instruction"} <= item.keys()
    ]
    store.repair(task, [{
        "code": "node_handoff_required", "evidence_ref": str(call.id),
        "frozen_reply": missing.draft, "missing_fields": missing.fields,
        **({"diagnostics": missing.diagnostics} if missing.diagnostics else {}),
        **({"prior_issues": review_issues} if review_issues else {}),
    }])
    if task["fragments"]:
        store.fragments(task["id"], [])
    runs.applied(call.id)
    return True, None


def correct_finish(store, task, call, finish):
    manifest = task["context_manifest"]
    scope = manifest["turn_scope"]
    draft = json.loads(task["candidate"])
    if (manifest.get("finish_repaired") or scope["surface"] not in {"conversation", "quiet"}
            or scope.get("debug_help")
            or draft["interaction"]["type"] != "none"
            or task["candidate_input"].get("selected_artifact")):
        return False
    corrected = {key: value for key, value in scope.items() if key != "wrap_up_request"}
    handoff = {"text": draft["text"]}
    if finish.finish_intent == "finish_requested":
        corrected.update(surface="conversation", wrap_up_request=finish.finish_quote)
    else:
        if finish.finish_intent == "uncertain":
            corrected["surface"] = "quiet"
        handoff["pacing"] = {"next_step": "wait_for_reply", "resume_at": ""}
    updated = {**manifest, "turn_scope": corrected, "finish_intent": finish.finish_intent,
               "finish_repaired": str(call.id)}
    candidate = node_candidate({**task, "context_manifest": updated, "issues": [],
                                "fragments": []}, json.dumps(handoff))
    inputs = {**reviewed_facts(task), "turn_scope": corrected,
              "review_routing": {"mode": "required", "reason": "finish_repair"}}
    store.context(task["id"], task["author_messages"], updated)
    store.state(task["id"], "checking", issues=[])
    store.candidate(task, task["candidate_call_id"], candidate, inputs)
    return True
