"""Assemble a five-question candidate from an immutable base and a slot-scoped reply."""

import json
import operator
from uuid import UUID

from leornian.modules.item_bank.generation_contracts import (
    AuthorSubmission,
    ContextVariant,
    ThresholdVariant,
)
from leornian.modules.item_bank.response_contracts import AuthoredResponseQuestion
from leornian.modules.item_bank.supply_contracts import REVIEW_ROLES, SLOTS, AuthoredQuestion


def item_slot(item):
    return item.get("question", item)["slot"]


def indexed(items):
    result = {item_slot(item): item for item in items}
    if len(result) != len(items) or not result.keys() <= set(SLOTS):
        raise ValueError("Each requested slot must appear once.")
    return result


def author_schema(document):
    schema = AuthorSubmission.model_json_schema()
    pack = document.model_json_schema()
    schema["$defs"].update(pack["$defs"])
    schema["properties"]["items"]["items"] = pack["properties"]["items"]["items"]
    return schema


def choice_author_schema(document, source_count):
    """Use positions in the frozen source list and the fixed A–D option order."""
    schema = author_schema(document)
    fields = schema["$defs"]["AuthoredQuestion"]["properties"]
    fields["options"]["items"] = {"type": "string", "minLength": 1, "maxLength": 500}
    fields["source_refs"]["items"] = {"type": "integer", "minimum": 1, "maximum": source_count}
    fields["source_refs"]["minItems"] = 1
    del fields["material_citations"]
    for name in ("ChoiceOption", "SourceRef", "MaterialCitation", "MaterialRef", "MaterialSpan"):
        schema["$defs"].pop(name, None)
    return schema


def author_submission(content, numbered_sources, prior=None):
    submitted = AuthorSubmission.model_validate_json(content, strict=True)
    for item in submitted.items if numbered_sources else ():
        options = item.get("options")
        if isinstance(options, list) and all(isinstance(text, str) for text in options):
            item["options"] = [
                {"key": key, "text": text} for key, text in zip("ABCD", options, strict=True)
            ]
        refs = item.get("source_refs")
        if isinstance(refs, list) and refs and all(type(index) is int for index in refs):
            if any(index < 1 or index > len(numbered_sources) for index in refs):
                raise ValueError("Select sources from the frozen pack.")
            item["source_refs"] = [numbered_sources[index - 1] for index in refs]
    if prior:
        saved = AuthorSubmission.model_validate_json(json.dumps(prior), strict=True)
        if submitted.base_pack_id != saved.base_pack_id:
            raise ValueError("The two batches must use the same base.")
        submitted.items.extend(saved.items)
        submitted.blueprints.extend(saved.blueprints)
    return submitted


def verified_author_batch(submission, scope, slots, kind):
    if (submission.base_pack_id != base_id(scope) or set(indexed(submission.items)) != set(slots)
            or sorted(item.slot for item in submission.blueprints) != sorted(slots)):
        raise ValueError("Include exactly the requested batch of questions and blueprints.")
    schema = {"choice": AuthoredQuestion, "response": AuthoredResponseQuestion}[kind]
    for item in submission.items:
        schema.model_validate_json(json.dumps(item), strict=True)
    return submission.model_dump(mode="json")


def affected_slots(parent, stages, mismatches, gate, transfer, findings):
    slots = set(mismatches)
    for stage in stages:
        report = stage["result"]
        if stage["role"] not in REVIEW_ROLES or not report:
            continue
        flagged = set()
        localized = False
        for item in report["items"]:
            if item["verdict"] != "pass":
                if edits := item.get("repair_slots"):
                    flagged.update(edits)
                    localized |= item["slot"] in SLOTS[2:4]
                else:
                    flagged.add(item["slot"])
                    flagged.update(item.get("related_slots", []))
        slots.update(flagged)
        if (report["assessment_independence"] != "supported" and not localized
                and flagged.isdisjoint(SLOTS[2:4])):
            slots.update(SLOTS[2:4])
    for pair in (gate or {}).get("relation_report", {}).get("comparisons", []):
        if pair["verdict"] != "distinct_decision":
            slots.update(slot for slot in (pair["left"], pair["right"]) if slot in SLOTS)
    for pair in (transfer or {}).get("report", {}).get("comparisons", []):
        if pair["verdict"] != "distinct_decision":
            pack_id, _, slot = pair["left"].partition(":")
            if pack_id == str(parent["id"]) and slot in SLOTS[:2]:
                slots.add(slot)
    slots.update(finding["slot"] for finding in findings or [])
    return [slot for slot in SLOTS if slot in slots] or list(SLOTS)


def normalized(text):
    return "".join(text.split()).casefold()


def matches_target(blueprint, difficulty, target):
    if not target:
        return True
    return (
        (not target.get("difficulty") or difficulty == target["difficulty"])
        and all(not target.get(field) or normalized(target[field]) == normalized(
            blueprint.get(field, "")
        ) for field in ("skill", "misconception"))
    )


def instantiate(template, rule: ThresholdVariant | ContextVariant, exposed):
    """Only render literal input data. Answer computation belongs to this bounded operator set."""
    if item_slot(template) not in SLOTS[:2]:
        raise ValueError("Controlled variants are restricted to ordinary practice.")
    if isinstance(rule, ContextVariant):
        question = template.get("question", template)
        if "{{context}}" not in question["prompt"]:
            raise ValueError("A context variant requires an inert label in the prompt.")
        for label in rule.labels:
            prompt = question["prompt"].replace("{{context}}", label)
            if normalized(prompt) not in exposed:
                item = {**question, "prompt": prompt}
                if "question" in template:
                    item = {**template, "question": item}
                return item, label
        return None
    compare = {"lt": operator.lt, "le": operator.le, "gt": operator.gt, "ge": operator.ge}
    if ("{{threshold}}" not in template["prompt"]
            or "{{values}}" not in template["prompt"] or "{{count}}" in template["prompt"]
            or "{{count}}" not in template["explanation"]):
        raise ValueError("A count variant needs public inputs and a private computed result.")
    options = {option["text"].strip(): option["key"] for option in template["options"]}
    if len(options) != 4 or not all(text.isascii() and text.isdecimal() for text in options):
        raise ValueError("A threshold variant needs four distinct unsigned integer choices.")
    if len({int(text) for text in options}) != 4:
        raise ValueError("Equivalent integer choices are not distinct.")
    selected = None
    for threshold in rule.thresholds:
        count = sum(compare[rule.comparison](value, threshold) for value in rule.values)
        correct = options.get(str(count))
        if not correct or threshold == rule.thresholds[0] and correct != template["correct_key"]:
            raise ValueError("The options must cover every result and the first key must match.")

        def render(text, threshold=threshold, count=count):
            text = text.replace("{{values}}", json.dumps(rule.values))
            text = text.replace("{{threshold}}", str(threshold)).replace("{{count}}", str(count))
            if "{{" in text or "}}" in text:
                raise ValueError("Unknown variant field.")
            return text

        prompt = render(template["prompt"])
        explanation = render(template["explanation"])
        if selected is None and normalized(prompt) not in exposed:
            selected = ({
                **template, "prompt": prompt, "explanation": explanation, "correct_key": correct,
            }, threshold)
    return selected


def assemble(row, schema, submission, base, exposed):
    scope = row["author_scope"]
    expected = set(scope["slots"])
    items = indexed(submission.items) if submission else {}
    designs = {design.slot: design for design in submission.blueprints} if submission else {}
    if (items.keys() != expected or designs.keys() != expected
            or submission and len(designs) != len(submission.blueprints)
            or submission and submission.base_pack_id != (base["id"] if base else None)):
        raise ValueError("Submit exactly the requested items and blueprints for this base.")
    original = indexed(base["document"]["items"]) if base else {}
    merged = dict(original)
    blueprints = dict(base["blueprints"]) if base else {}
    for slot, instance in scope.get("variants", {}).items():
        item = instance["item"]
        if normalized(item.get("question", item)["prompt"]) in exposed:
            raise ValueError("The selected variant has since been exposed.")
        merged[slot] = instance["item"]
        blueprints[slot] = {**blueprints[slot], "parameter": instance["parameter"]}
    for slot, item in items.items():
        design = designs[slot]
        metadata = design.model_dump(mode="json", exclude_none=True)
        if design.variant:
            if isinstance(design.variant, ThresholdVariant) and row["kind"] != "choice":
                raise ValueError("Threshold counts require a numeric single-choice question.")
            rendered = instantiate(item, design.variant, exposed)
            if not rendered:
                raise ValueError("The entire variant domain has been exposed.")
            instance, parameter = rendered
            metadata.update(template=item, family=f"{row['id']}:{slot}", parameter=parameter)
            item = instance
        merged[slot] = item
        blueprints[slot] = metadata
    document = schema.model_validate_json(json.dumps({
        "items": [merged[slot] for slot in SLOTS],
        "public_notes": submission.public_notes if submission else [],
    }), strict=True)
    for question in document.items:
        design = blueprints.get(question.slot)
        if not design:
            continue  # Retained questions authored before blueprints were introduced.
        if question.slot in SLOTS[:2] and not matches_target(
            design, question.difficulty, row["practice_target"],
        ):
            raise ValueError("Practice does not match its frozen skill or difficulty.")
        if question.slot in expected:
            design.update(kind=row["kind"], difficulty=question.difficulty)
            if row["kind"] == "response":
                design["response_type"] = question.public().response_type
    return document, blueprints


def initial_scope(base_id=None, slots=SLOTS, variants=None):
    return {
        "layout": "item-prefix.v9",
        "base_pack_id": str(base_id) if base_id else None,
        "slots": list(slots), "variants": variants or {},
    }


def base_id(scope):
    return UUID(scope["base_pack_id"]) if scope and scope["base_pack_id"] else None
