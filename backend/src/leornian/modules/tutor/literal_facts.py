"""Bounded, non-executing checks for Python teaching drafts and independent review."""

import ast
import re
from itertools import chain

_SPAN = re.compile(r"(?<!`)`([^`\r\n]{1,192})`(?!`)")
_INTEGER = r"[+-]?(?:0|[1-9][0-9]{0,8})"
_ATOM = re.compile(rf'''(?:{_INTEGER}|'[^'\\\r\n]*'|"[^"\\\r\n]*")''')
_RANGE = re.compile(rf"range\(\s*({_INTEGER}(?:\s*,\s*{_INTEGER}){{0,2}})\s*\)")
_FOR_RANGE = re.compile(r"for\s+[^\W\d]\w*\s+in\s+(range\([^()]*\))\s*:")
_SEQUENCE = re.compile(r"(?:([A-Za-z_]\w*)\s*=\s*)?(\[.*\]|'.*'|\".*\")")
_LOOKUP = re.compile(rf"([A-Za-z_]\w*)\[\s*({_INTEGER})\s*\]")
_INDEX_CLAIM = re.compile(
    r"(?:^|[。！？；，,;!\n])\s*"
    r"(`([^`\n]+)`\s*(?:"
    r"(?:就?是|为)(?:第[一二三四五六七八九十0-9]+个|最后一个|一个)?(?:合法|有效)?(?:下标|索引)"
    r"|is (?:an? |the )?(?:first |last )?(?:valid )?index))"
    r"(?=\s*(?:[。！；，,;!.]|$))", re.I,
)
_ORDINAL_CLAIM = re.compile(
    r"(?:^|[。！？；，,;!\n])\s*"
    r"(`([^`\n]+)`\s*(?:取|访问|要求|指向|对应)(?:的是)?\s*第\s*([0-9]{1,9})\s*"
    r"(?:个位置|个元素|个字符|项))(?=真的存在|存在|[。！；，,;!.]|$)"
)
_RESULT_CLAIM = re.compile(
    r"(?:^|[。！？；，,;!\n])\s*"
    r"(`([^`\n]+)`\s*(?:的结果是|返回|得到|结果为|returns|yields)\s*`([^`\n]+)`)"
    r"(?=\s*(?:[。！；，,;!.]|$))", re.I,
)
_POSITIVE_ZERO = re.compile(
    r"(?:^|[。！？；，,;!\n])\s*((?:合法|有效)?正(?:下标|索引)"
    r"\s*(?:是|为|从|包括)\s*`?0`?)(?=[、，,。；;~至到]|$)"
)
_INDEX_LIST = re.compile(
    r"(?:^|[。！？；，,;!\n])\s*"
    r"((?:(?:所有|全部)?(?:合法|有效)(?:下标|索引)(?:是|为|只有)|(?:all )?valid indices are)"
    r"\s*(`?[0-9]{1,9}`?(?:\s*[、,，]\s*`?[0-9]{1,9}`?)+))"
    r"(?=\s*(?:[。；;.]|$))", re.I,
)


def _items(literal):
    if literal[0] != "[":
        return literal[1:-1] if _ATOM.fullmatch(literal) else None
    body = literal[1:-1].strip()
    items = []
    while body:
        atom = _ATOM.match(body)
        if not atom:
            return None
        items.append(atom.group())
        body = body[atom.end():].lstrip()
        if body and not body.startswith(","):
            return None
        body = body[1:].lstrip()
    return items


def _range_result(arguments, *, boundaries):
    values = [int(value) for value in arguments.split(",")]
    if len(values) == 3 and values[2] == 0:
        return {"error": "ValueError"}
    sequence = range(*values)
    result = {"count": len(sequence)}
    if sequence:
        result.update(first=sequence[0], last=sequence[-1])
    if boundaries:
        result.update(step=sequence.step, exclusive_stop=sequence.stop,
                      first_excluded=sequence.start + len(sequence) * sequence.step)
    return result


def _atom(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, str):
        if type(node.value) is str or abs(node.value) < 10**9:
            return node.value
    if (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd))
            and isinstance(node.operand, ast.Constant) and type(node.operand.value) is int):
        number = _atom(node.operand)
        return -number if isinstance(node.op, ast.USub) else number
    raise ValueError


def _literal(node):
    if isinstance(node, (ast.List, ast.Tuple)):
        values = [_atom(item) for item in node.elts]
        return tuple(values) if isinstance(node, ast.Tuple) else values
    if isinstance(node, ast.Dict):
        return {_atom(key): _atom(value)
                for key, value in zip(node.keys, node.values, strict=True)}
    return _atom(node)


def _expression(text):
    if len(text) > 192 or "\\" in text or "#" in text:
        return None
    try:
        return ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError):
        return None


def _literal_result(expression, bindings):
    node = _expression(expression)
    fact = {"expr": expression}

    def source(target):
        if isinstance(target, ast.Name):
            declaration, value = bindings[target.id]
            fact["if_literal"] = declaration
            return value
        return _literal(target)

    if isinstance(node, ast.Subscript):
        value = source(node.value)
        if not isinstance(value, (dict, str, list, tuple)):
            return None
        if isinstance(node.slice, ast.Slice) and not isinstance(value, dict):
            bounds = [None if bound is None else _atom(bound) for bound in
                      (node.slice.lower, node.slice.upper, node.slice.step)]
            if any(bound is not None and type(bound) is not int for bound in bounds):
                return None
            if bounds[2] == 0:
                return {**fact, "error": "ValueError"}
            result = value[slice(*bounds)]
        else:
            key = _atom(node.slice)
            if not isinstance(value, dict) and type(key) is not int:
                return None
            try:
                result = value[key]
            except (KeyError, IndexError) as error:
                return {**fact, "error": type(error).__name__}
    elif isinstance(node, ast.Call) and not node.keywords:
        if (isinstance(node.func, ast.Attribute) and node.func.attr == "get"
                and len(node.args) in (1, 2)):
            mapping = source(node.func.value)
            if not isinstance(mapping, dict):
                return None
            key = _atom(node.args[0])
            fact["key_present"] = key in mapping
            result = mapping.get(key, _atom(node.args[1]) if len(node.args) == 2 else None)
        elif isinstance(node.func, ast.Name) and len(node.args) == 1:
            argument = node.args[0]
            if (node.func.id == "len" and isinstance(argument, ast.Call)
                    and isinstance(argument.func, ast.Name) and argument.func.id == "range"
                    and not argument.keywords and 1 <= len(argument.args) <= 3):
                values = [_atom(item) for item in argument.args]
                if not all(type(item) is int for item in values):
                    return None
                if len(values) == 3 and not values[2]:
                    return {**fact, "error": "ValueError"}
                return {**fact, "value_literal": str(len(range(*values)))}
            value = source(argument)
            if node.func.id == "len" and isinstance(value, (list, tuple, str, dict)):
                result = len(value)
            elif node.func.id == "int" and isinstance(value, str) and "_" not in value:
                try:
                    result = int(value, 10)
                except ValueError:
                    return {**fact, "error": "ValueError"}
            elif node.func.id == "str" and type(value) is int:
                result = str(value)
            else:
                return None
        else:
            return None
    else:
        return None
    return {**fact, "value_literal": repr(result)}


def _extra_facts(snippets, declarations, results):
    bindings = {}
    for snippet in declarations:
        name, separator, literal = snippet.partition("=")
        name = name.strip()
        if not separator or not name.isidentifier() or name in bindings:
            continue
        try:
            bindings[name] = (snippet, _literal(_expression(literal.strip())))
        except ValueError:
            continue
    for expression in snippets:
        if len(results) == 2:
            return
        if any(expression in (fact.get("expr"), fact.get("lookup")) for fact in results):
            continue
        try:
            fact = _literal_result(expression, bindings)
        except (KeyError, ValueError):
            continue
        if fact:
            results.append(fact)


def _python_course(node):
    technologies = (node.get("curriculum") or {}).get("technologies") or []
    if len(technologies) != 1 or not re.fullmatch(
        r"python(?:\s*3(?:\.\d+)*)?", technologies[0]["name"], re.IGNORECASE,
    ):
        return False
    version = technologies[0].get("version")
    return not version or bool(re.fullmatch(r"3(?:\.\d+)*", version))


def node_literal_examples(node, history, learner_text):
    """Keep recent learner-supplied examples conditional and local to the exact node."""
    focus = node.get("focus")
    if not focus or focus.get("kind") != "node" or not _python_course(node):
        return []
    records = history.get("conversation_history", [])
    seen, examples = set(), []
    current = {"focus": focus, "learner_text": learner_text}
    for record in chain((current,), reversed(records)):
        if record.get("focus") != focus:
            break
        for match in reversed(list(_SPAN.finditer(record.get("learner_text") or ""))):
            name, separator, expression = match[1].partition("=")
            name = name.strip()
            if not separator or not name.isidentifier() or name in seen:
                continue
            seen.add(name)
            try:
                value = _literal(_expression(expression.strip()))
            except ValueError:
                continue
            if not isinstance(value, (str, list, tuple, dict)):
                continue
            size = len(value)
            example = {"if_literal": match[1], "length": size}
            if "turn_id" in record:
                example["turn_id"] = record["turn_id"]
            if isinstance(value, dict):
                example["zero_valued_keys"] = [k for k, v in value.items() if v == 0]
            else:
                example["inclusive_bounds"] = [-size, size - 1] if size else []
            examples.append(example)
            if len(examples) == 2:
                return examples
    return examples


def python_literal_facts(inputs, text, *, boundaries=False, extended=False):
    node = inputs.get("node", {})
    if not _python_course(node):
        return []
    current = [text, *reversed(inputs.get("learner_messages", []))]
    snippets = list(dict.fromkeys(
        match[1].strip() for message in current for match in _SPAN.finditer(message)
    ))
    current_snippets = snippets.copy()
    lookups = [found for snippet in snippets if (found := _LOOKUP.fullmatch(snippet))]
    results = []
    for snippet in snippets:
        loop = _FOR_RANGE.match(snippet) if boundaries else None
        expression = loop[1] if loop else snippet
        if match := _RANGE.fullmatch(expression):
            if any(fact["expr"] == expression for fact in results):
                continue
            fact = {"expr": expression, **_range_result(match[1], boundaries=boundaries)}
            if extended and "step" in fact:
                fact["start"] = 0 if "," not in match[1] else int(match[1].split(",")[0])
            results.append(fact)
            if len(results) == 2:
                return results
    if not extended and not lookups and not re.search(
        r"下标|索引|切片|\b(?:index|indices|slice)\b|\w+\[[^\]\r\n]+\]", text, re.I,
    ):
        return results
    focus = node.get("focus")
    if focus and focus.get("kind") == "node" and (not extended or lookups or any(
        "[" in snippet or ".get(" in snippet for snippet in current_snippets
    )):
        for record in reversed(inputs.get("history", {}).get("conversation_history", [])):
            if record.get("focus") != focus:
                break
            snippets.extend(match[1].strip() for match in
                            _SPAN.finditer(record.get("learner_text") or ""))
    lookup_names = {lookup[1] for lookup in lookups}
    for snippet in dict.fromkeys(snippets):
        if extended and not lookups and not re.search(r"下标|索引|\bind(?:ex|ices)\b", text, re.I):
            break
        match = _SEQUENCE.fullmatch(snippet) or _SEQUENCE.fullmatch(snippet.partition(";")[0])
        if not match:
            continue
        name, literal = match.groups()
        if not name and not literal.startswith("[") or lookups and name not in lookup_names:
            continue
        items = _items(literal)
        if items is None:
            continue
        size = len(items)
        fact = {"if_literal": match[0], "length": size, "integer_index_count": 2 * size,
                "inclusive_bounds": [-size, size - 1] if size else []}
        for lookup in lookups:
            if name == lookup[1]:
                index = int(lookup[2])
                fact["index"] = index
                fact["lookup"] = lookup[0]
                if -size <= index < size:
                    fact["value_literal"] = (items[index] if isinstance(items, list)
                                             else repr(items[index]))
                else:
                    fact["error"] = "IndexError"
                break
        results.append(fact)
        break
    if extended:
        _extra_facts(current_snippets, snippets, results)
    return results


def literal_conflicts(inputs, text, examples=()):
    if "```" in text or not _python_course(inputs.get("node", {})):
        return []
    conflicts = []
    for match in _POSITIVE_ZERO.finditer(text):
        conflicts.append({
            "code": "positive_index_zero", "evidence_ref": match[1],
            "repair_instruction": "Zero is nonnegative, not positive. Qualify or omit this.",
        })
    sizes = {item["length"] for item in examples if item.get("inclusive_bounds")}
    if len(sizes) == 1 and not re.search(
        r"非负|正向下标|从前往后|不(?:看|考虑|含)负|non[- ]?negative",
        "\n".join([*inputs.get("learner_messages", []), text]), re.I,
    ):
        forward = list(range(sizes.pop()))
        for match in _INDEX_LIST.finditer(text):
            if [int(number) for number in re.findall(r"[0-9]+", match[2])] == forward:
                conflicts.append({
                    "code": "incomplete_index_domain", "evidence_ref": match[1],
                    "repair_instruction": (
                        "These are the nonnegative indices, not the whole valid domain. "
                        "Qualify the list or omit it if unnecessary."
                    ),
                })
    for match in _RESULT_CLAIM.finditer(text):
        try:
            fact = _literal_result(match[2].strip(), {})
            if not fact or "value_literal" not in fact:
                continue
            expected = _literal(_expression(fact["value_literal"]))
            claimed = _literal(_expression(match[3].strip()))
        except (KeyError, ValueError):
            continue
        if expected != claimed:
            conflicts.append({
                "code": "literal_result", "evidence_ref": match[1],
                "repair_instruction": "Recheck this literal result or remove the unneeded claim. "
                                      "Do not reveal the solution in a hint.",
            })
    return conflicts


def lookup_index_conflict(text, examples):
    if not examples or "```" in text:
        return None
    for claim in _INDEX_CLAIM.finditer(text):
        for fact in examples:
            value = fact.get("value_literal")
            if (claim[2] == fact.get("lookup") and value
                    and value.startswith(("'", '"'))):
                return list(claim.span(1))
    for claim in _ORDINAL_CLAIM.finditer(text):
        for fact in examples:
            if (claim[2] == fact.get("lookup") and fact["index"] >= 0
                    and int(claim[3]) != fact["index"] + 1):
                return list(claim.span(1))
    return None
