from leornian.agent_runtime.context_compaction import (
    encode,
)
from leornian.agent_runtime.course_layouts import _COURSE_CURRICULUM_FIELDS
from leornian.agent_runtime.course_snapshot import _canonical


def _short_selection_refs(entries, records, *, field, defaults):
    """Keep explicit row metadata while shortening references to a complete visible record."""
    packed = []
    for entry in entries:
        if not isinstance(entry, dict) or not defaults.keys() <= entry.keys():
            packed.append(entry)
            continue
        index = entry.get("conversation_index")
        if (type(index) is not int or not 0 <= index < len(records)
                or not isinstance(records[index].get(field), str)):
            packed.append(entry)
            continue
        overrides = {
            key: value for key, value in entry.items() if key != "conversation_index"
            and (key not in defaults or value != defaults[key])
        }
        packed.append([index, overrides] if overrides else index)
    return packed


def _refer_to_transcript(selection, records, *, short_selections=False):
    """Keep the selected ranges and their metadata, with one copy of the published text."""
    available = {record["turn_id"]: (index, record) for index, record in enumerate(records)}

    def reference(turn_id, text, field, start):
        found = available.get(turn_id)
        if found is None or not isinstance(start, int) or start < 0:
            return None
        index, record = found
        original = record.get(field)
        if (not isinstance(original, str) or not isinstance(text, str)
                or not original.startswith(text, start)):
            return None
        end = start + len(text)
        return index, record, {} if end == len(original) else {"end": end}

    def excerpt_reference(entry, field, identity):
        if not isinstance(entry, dict) or not set(identity) <= entry.keys():
            return
        span = entry.get("excerpt")
        if (not isinstance(span, dict)
                or not {"text", "start", "end", "original_length", "truncated"} <= span.keys()):
            return
        found = reference(entry["turn_id"], span["text"], field, span["start"])
        if found is None:
            return
        index, record, _ = found
        if span["end"] != span["start"] + len(span["text"]):
            return
        original = record[field]
        defaults = {
            "text": span["text"], "start": 0, "end": len(original),
            "original_length": len(original),
            "truncated": span["start"] != 0 or span["end"] != len(original),
        }
        compact = {key: value for key, value in span.items()
                   if key not in defaults or value != defaults[key]}
        metadata = {**record, "node_key": record["focus"].get("node_key")}
        values = {key: value for key, value in entry.items()
                  if key not in identity or value != metadata[key]}
        values["excerpt"] = compact
        entry.clear()
        entry.update(conversation_index=index, **values)

    for group in selection.get("delivered_teaching", []):
        for entry in group["extracts"]:
            excerpt_reference(entry, "tutor_text", ("turn_id", "completed_at", "focus"))
    for entry in selection.get("learner_messages", []):
        excerpt_reference(entry, "learner_text", ("turn_id", "node_key"))
    for field in ("retained_quotes", "prior_replies"):
        for entry in selection.get(field, []):
            references = {}
            for key, source, start in (
                ("tutor_excerpt", "tutor_text", entry.get("offset", 0)),
                ("learner_excerpt", "learner_text", 0),
            ):
                found = reference(entry.get("turn_id"), entry.get(key), source, start)
                if found is not None:
                    index, _, span = found
                    references[key] = span
            if references:
                values = {key: value for key, value in entry.items() if key != "turn_id"}
                values.update(references)
                entry.clear()
                entry.update(conversation_index=index, **values)
    if short_selections:
        defaults = {"kind": "teaching", "excerpt": {}, "sources": [], "material_citations": []}
        for group in selection.get("delivered_teaching", []):
            group["extracts"] = _short_selection_refs(
                group["extracts"], records, field="tutor_text", defaults=defaults,
            )
        if "learner_messages" in selection:
            selection["learner_messages"] = _short_selection_refs(
                selection["learner_messages"], records, field="learner_text",
                defaults={"kind": "learner_self_report", "excerpt": {}},
            )


def _published_course_header(evidence):
    """Move the currently authorized course facts ahead of the transcript."""
    header = {}
    node = evidence.get("node")
    if isinstance(node, dict) and "goal" in node:
        header["node"] = {"goal": _canonical(node.pop("goal"))}
        if not node:
            del evidence["node"]
    for section, key, names in (
        ("node", "curriculum", _COURSE_CURRICULUM_FIELDS),
        ("workspace", "execution_environments", ("plan_id", "plan_revision", "recipes")),
    ):
        source = evidence.get(section)
        detail = source.get(key) if isinstance(source, dict) else None
        if isinstance(detail, dict):
            selected = {name: _canonical(detail.pop(name)) for name in names if name in detail}
            if selected:
                header.setdefault(section, {})[key] = selected
                if not detail:
                    del source[key]
                if not source:
                    del evidence[section]
    return header


def _compact_unobserved_assessment(evidence):
    observations = evidence.get("observations")
    assessment = observations.get("assessment") if isinstance(observations, dict) else None
    if (not isinstance(assessment, dict)
            or assessment.keys() != {"dimensions", "total_receipts", "recent_receipts"}
            or type(assessment["total_receipts"]) is not int
            or assessment["total_receipts"] != 0 or assessment["recent_receipts"] != []):
        return
    dimensions = assessment["dimensions"]
    names = ("concept", "execution", "transfer")
    if not isinstance(dimensions, list) or len(dimensions) != len(names):
        return
    counts = ("evidence_count", "passed_count", "failed_count", "error_count",
              "assisted_count", "independent_pass_count")
    fields = {"dimension", "status", "latest_receipt", "latest_at", *counts}
    unobserved = []
    for dimension in dimensions:
        if (not isinstance(dimension, dict) or dimension.keys() != fields
                or dimension["dimension"] not in names or dimension["status"] != "unobserved"
                or dimension["latest_receipt"] is not None or dimension["latest_at"] is not None
                or any(type(dimension[key]) is not int or dimension[key] != 0 for key in counts)):
            return
        unobserved.append(dimension["dimension"])
    if len(set(unobserved)) == len(names):
        observations["assessment"] = {"unobserved_dimensions": unobserved}


def _activity_evidence(evidence):
    """Project an already verified receipt without the UI transport envelope."""
    observations = evidence.get("observations", {})
    public = observations.get("public_result")
    origin = evidence.get("origin", {})
    if not public or not (origin.get("trigger_ref") or "").startswith(
        ("demo:", "choice:", "response:"),
    ):
        return
    # The host keeps the complete binding for revalidation before publication.
    ref = public.get("content_ref") or {}
    identity = ref.get("public_identity")
    if (not identity or not public.get("id") or not ref.get("id")
            or origin.get("source_artifact_id") != public["id"]
            or origin.get("source_revision") != public.get("revision")
            or origin.get("content_identity") != identity):
        return
    for name in ("turn_id", "started_at", "id", "content_identity"):
        origin.pop(name, None)
    for name in ("conversation_id", "timeline_item_id", "created_at"):
        public.pop(name, None)
    del ref["public_identity"]
    for binding in public.get("demo_bindings", []):
        binding.pop("nonce", None)
        for report in binding.get("completions", []):
            for key, value in (
                ("artifact_id", public["id"]), ("component_id", binding["component_id"]),
                ("presentation_id", ref["id"]), ("content_identity", identity),
            ):
                if report.get(key) == value:
                    del report[key]


def _event_context(evidence, author):
    current = {}
    for section, names in (
        ("node", ("focus", "confirmed_node", "node_material_plan")),
        ("workspace", ("session",)),
        ("materials", ("material_demand",) if author else ()),
    ):
        source = evidence.get(section, {})
        for name in names:
            if isinstance(source.get(name), dict):
                current[name] = _canonical(source.pop(name))
    return current


def _problem_reference(problem, problems):
    if isinstance(problem, dict) and problem.get("turn_id") in problems:
        source, text = problems[problem["turn_id"]]
        if problem == {"turn_id": problem["turn_id"], "condition_id": None,
                       "learner_message": {"text": text, "start": 0, "end": len(text),
                                           "original_length": len(text), "truncated": False}}:
            return source
    return problem


def _group_extracts(group, contexts, problems):
    if group.keys() != {"node_key", "title", "delivered_count", "extracts"}:
        return group
    extracts = []
    for entry in group["extracts"]:
        if not (isinstance(entry, list) and len(entry) == 2 and type(entry[0]) is int
                and 0 <= entry[0] < len(contexts) and isinstance(entry[1], dict)
                and "debug_help" in entry[1]):
            return group
        index, metadata = entry
        node = contexts[index].get("confirmed_node", {})
        if (node.get("key"), node.get("title")) != (group["node_key"], group["title"]):
            return group
        overrides = dict(metadata)
        if overrides["debug_help"] is None:
            del overrides["debug_help"]
        if "debug_problem" in overrides:
            overrides["debug_problem"] = _problem_reference(overrides["debug_problem"], problems)
        extracts.append([index, overrides] if overrides else index)
    return [group["delivered_count"], extracts] if extracts else group


def _teaching_events(records, contexts, current, selection, preceding=None, *, inherit_focus=False,
                     session_prefix=False, compact_session=False):
    events = []
    previous = {}
    for record, context in zip([*records, None], [*contexts, current], strict=True):
        if context != previous:
            change = {key: context.get(key) for key in sorted(previous.keys() | context.keys())
                      if previous.get(key) != context.get(key)}
            updates = {}
            same_focus = previous.get("focus") == context.get("focus")
            if session_prefix and (same_focus or compact_session):
                for key, value in list(change.items()):
                    if not same_focus and key != "session" and not key.startswith("workspace."):
                        continue
                    prior = previous.get(key)
                    if (not isinstance(value, dict) or not isinstance(prior, dict)
                            or prior.keys() != value.keys()
                            or any(prior.get(field) != value.get(field) for field in (
                                "id", "key", "node_key", "binding_id", "binding_revision",
                            ))):
                        continue
                    delta = {name: item for name, item in value.items()
                             if item != prior[name]}
                    if len(encode(delta)) + 20 < len(encode(value)):
                        updates[key] = delta
                        del change[key]
            events.append({"change": change, **({"update": updates} if updates else {})})
            previous = context
        if record is not None:
            if (inherit_focus and isinstance(context.get("focus"), dict)
                    and record.get("focus") == context["focus"]):
                record = {key: value for key, value in record.items() if key != "focus"}
            events.append(record)
    groups = selection.get("delivered_teaching")
    if groups or preceding:
        problems = {record["turn_id"]: (index, record["learner_text"])
                    for index, record in enumerate(records)
                    if isinstance(record.get("learner_text"), str)}
    if preceding:
        for index, record in enumerate(records):
            if record["turn_id"] == preceding.get("turn_id"):
                preceding.pop("turn_id")
                preceding["conversation_index"] = index
                break
        if "debug_problem" in preceding:
            preceding["debug_problem"] = _problem_reference(preceding["debug_problem"], problems)
    if groups:
        selection["delivered_teaching"] = [
            _group_extracts(group, contexts, problems) for group in groups
        ]
    return events


def compact_turn_selection(selection):
    replies = selection.get("prior_replies", [])
    for position, reply in enumerate(replies):
        if not isinstance(reply, dict) or reply.keys() != {
            "conversation_index", "tutor_excerpt", "learner_excerpt",
        } or reply["learner_excerpt"] != {}:
            continue
        tutor = reply["tutor_excerpt"]
        index = reply["conversation_index"]
        if tutor == {}:
            replies[position] = index
        elif isinstance(tutor, dict) and tutor.keys() == {"end"}:
            replies[position] = [index, tutor["end"]]
    messages = selection.get("learner_messages")
    groups = selection.get("delivered_teaching")
    if (not messages or len(messages) < 3 or not all(type(index) is int for index in messages)
            or not groups or not all(isinstance(group, list) for group in groups)):
        return
    indices = [entry if type(entry) is int else entry[0]
               for _, extracts in groups for entry in extracts]
    if messages == sorted(indices):
        selection["learner_messages"] = "by_extract"


def compact_paired_picks(selection):
    if selection.get("learner_messages") != "by_extract":
        return
    groups = []
    for count, extracts in selection["delivered_teaching"]:
        group = [count]
        for entry in extracts:
            if type(entry) is int:
                group.append(entry)
                continue
            index, metadata = entry
            help_data = metadata.get("debug_help") or {}
            if (metadata.keys() - {"debug_help", "debug_problem"}
                    or help_data.keys() != {"mode"}):
                return
            pick = [index, help_data["mode"]]
            if "debug_problem" in metadata:
                if type(metadata["debug_problem"]) is not int:
                    return
                pick.append(metadata["debug_problem"])
            group.append(pick)
        groups.append(group)
    del selection["delivered_teaching"], selection["learner_messages"]
    selection["paired_picks"] = groups


def compact_turn_controls(data, *, author):
    evidence = data if author else data["turn_evidence"]
    compact_paired_picks(evidence["history"])
    if author:
        return
    scope = evidence.get("turn_scope") or {}
    source = (scope.get("debug_help") or {}).get("source")
    if evidence.get("debug_preference_effects") == {
        "known_defaults": [], "standing_change": None, "current_help_source": source,
    }:
        evidence["debug_preference_effects"] = "scope_only"


def compact_plain_turn(data, *, author, keep_observations=False):
    evidence = data if author else data["turn_evidence"]
    continuity = evidence.get("node", {}).get("node_continuity") or {}
    if (continuity.keys() == {"resume_at", "checked_topics"}
            and continuity["checked_topics"] == [] and isinstance(continuity["resume_at"], str)
            and evidence.get("origin") == {"kind": "learner_message"}
            and evidence.get("workspace") == {"artifact_index_is_page": True}
            and (evidence.get("observations") == {}
                 or keep_observations and isinstance(evidence.get("observations"), dict))
            and evidence.get("materials") == {"materials": []}
            and evidence["history"].get("omissions") == {"older_receipt_details": 0}):
        evidence["plain_resume_at"] = continuity["resume_at"]
        del evidence["node"]["node_continuity"], evidence["history"]["omissions"]
        if not evidence["node"]:
            del evidence["node"]
        for key in ("origin", "workspace", "materials"):
            del evidence[key]
        if not evidence["observations"]:
            del evidence["observations"]
    candidate = data.get("candidate")
    if (author or not isinstance(candidate, dict)
            or candidate.get("interaction") != {"type": "none"}):
        return
    pacing = candidate.get("pacing") or {}
    if (pacing.keys() == {"next_step", "resume_at", "check_topic"}
            and pacing["resume_at"] == "" and pacing["check_topic"] is None):
        candidate["text_handoff"] = pacing["next_step"]
        del candidate["pacing"], candidate["interaction"]


def teaching_state(evidence):
    state = {}
    workspace = evidence.get("workspace", {})
    environments = workspace.get("execution_environments", {})
    observations = evidence.get("observations", {})
    choice = evidence.get("node", {}).get("node_continuity", {}).get("practice_choice") or {}
    if choice.get("choice") in {"defer", "request"}:
        state["node.node_continuity.practice_choice.choice"] = choice["choice"]
    for section, source, fields in (
        ("workspace", workspace, ("artifacts", "artifact_jobs", "learner_example_run_languages")),
        ("workspace.execution_environments", environments, ("demands", "usable_environments")),
        ("observations", observations, ("unresolved",)),
    ):
        for field in fields:
            if source.get(field) == []:
                state[f"{section}.{field}"] = []
    engine = environments.get("engine")
    if isinstance(engine, dict) and engine.keys() == {"status"}:
        state["workspace.execution_environments.engine"] = engine
    if observations.get("project_state") == {"basis": "submitted_snapshots", "submissions": []}:
        state["observations.project_state"] = observations["project_state"]
    current = {"observations": {"assessment": observations.get("assessment")}}
    _compact_unobserved_assessment(current)
    assessment = current["observations"]["assessment"]
    if isinstance(assessment, dict) and assessment.keys() == {"unobserved_dimensions"}:
        state["observations.assessment"] = assessment
    return state


def _project_events(evidence, current):
    current.update(teaching_state(evidence))
    style = evidence.get("explicit_teaching_style", {})
    if "learner_confirmed" in style:
        current["explicit_teaching_style.learner_confirmed"] = style["learner_confirmed"]
    curriculum = evidence.get("node", {}).get("curriculum", {})
    if "nodes" in curriculum:
        current["node.curriculum.nodes"] = _canonical(curriculum["nodes"])
    for path in current:
        if "." in path:
            *parents, field = path.split(".")
            section = evidence
            for parent in parents:
                section = section[parent]
            section.pop(field, None)
    origin = evidence.get("origin", {})
    if origin.get("kind") == "learner_message":
        origin.pop("turn_id", None)
        origin.pop("started_at", None)


def _compact_extract_citations(extract):
    citations = extract.get("material_citations")
    if not isinstance(citations, list) or len(citations) < 2:
        return
    binding = ("binding_id", "binding_revision", "purpose")
    if not all(isinstance(item, dict) and item.keys() == {*binding, "ref"}
               and isinstance(item["ref"], dict) for item in citations):
        return
    shared = {key: citations[0][key] for key in binding}
    if any(item[key] != shared[key] for item in citations for key in binding):
        return
    refs = [item["ref"] for item in citations]
    defaults = {
        key: refs[0][key] for key in ("document_id", "document_revision", "selection_id")
        if key in refs[0] and all(key in ref and ref[key] == refs[0][key] for ref in refs)
    }
    extract["material_citations"] = {
        "shared": {**shared, "ref": defaults},
        "refs": [{key: value for key, value in ref.items() if key not in defaults} for ref in refs],
    }


def stable_course_facts(snapshot, data, *, author):
    evidence = data if author else data["turn_evidence"]
    history = snapshot.pop("history")
    selection = evidence["history"]
    if "learner_stated" in selection:
        history = {"learner_stated": _canonical(selection.pop("learner_stated")), **history}
    key = "response_language" if author else "interaction_selection_checks"
    if key in data:
        snapshot[key] = _canonical(data.pop(key))
    snapshot["history"] = history
    materials = evidence.get("materials", {})
    if materials.get("material_citations") and materials.get("bound_materials"):
        citations = [
            {key: source[key] for key in ("binding_id", "binding_revision", "purpose")}
            | {"ref": block["ref"]}
            for source in materials["bound_materials"] for block in source["blocks"]
        ]
        if citations == materials["material_citations"]:
            del materials["material_citations"]
            materials["material_citations_from"] = "bound_materials"
    for group in selection.get("delivered_teaching", []):
        extracts = group[1] if isinstance(group, list) else group["extracts"]
        for entry in extracts:
            if isinstance(entry, list):
                entry = entry[1]
            if isinstance(entry, dict):
                _compact_extract_citations(entry)
