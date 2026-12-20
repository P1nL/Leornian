"""Local ranking adapters. Each adapter returns IDs from the supplied course scope."""

import re
from collections import Counter, defaultdict
from itertools import combinations

from leornian.modules.knowledge.retrieval import terms
from leornian.shared_kernel.errors import BusinessError

TOP = 40


def _llamaindex(items, query):
    from llama_index.core.schema import TextNode
    from llama_index.retrievers.bm25 import BM25Retriever

    wanted = set(terms(query))
    nodes = [
        TextNode(id_=key, text=row["text"])
        for key, row in items.items()
    ]
    lexical = []
    matches = {node.id_ for node in nodes if wanted.intersection(terms(node.text))}
    if matches:
        model = BM25Retriever.from_defaults(
            nodes=[node for node in nodes if terms(node.text)],
            tokenizer=terms, skip_stemming=True, similarity_top_k=TOP,
        )
        lexical = [hit.node.id_ for hit in model.retrieve(query) if hit.node.id_ in matches]
    return lexical


def _pageindex(items, query):
    from pageindex.page_index_md import build_tree_from_nodes

    wanted = set(terms(query))
    if not wanted:
        return []
    documents = defaultdict(list)
    for key, row in items.items():
        documents[(row["document_id"], row["document_revision"])].append(key)
    scored = []
    for keys in documents.values():
        nodes, members = [], []
        parents, previous = [], ()
        title = items[keys[0]]["title"]
        nodes.append({"level": 1, "title": title, "line_num": 0, "text": ""})
        members.append([])
        for key in sorted(
            keys, key=lambda key: (items[key]["document_ordinal"], items[key]["span_start"], key)
        ):
            path = tuple(items[key]["section_path"])
            shared = next(
                (i for i, (a, b) in enumerate(zip(previous, path, strict=False)) if a != b),
                min(len(previous), len(path)),
            )
            parents = parents[:shared]
            for level, heading in enumerate(path[shared:], start=shared + 2):
                parents.append(len(nodes))
                nodes.append({"level": level, "title": heading, "line_num": len(nodes), "text": ""})
                members.append([])
            members[parents[-1] if parents else 0].append(key)
            previous = path

        stack = [(node, 0) for node in build_tree_from_nodes(nodes)]
        while stack:
            node, inherited = stack.pop()
            title_match = len(wanted.intersection(terms(node["title"])))
            for key in members[node["line_num"]]:
                text_match = len(wanted.intersection(terms(items[key]["text"])))
                score = 3 * text_match + 2 * title_match + inherited
                if score:
                    scored.append((-score, -text_match, items[key]["document_ordinal"], key))
            stack.extend((child, max(title_match, inherited)) for child in node["nodes"])
    return [row[-1] for row in sorted(scored)[:TOP]]


def _anchors(items, query):
    wanted = set(terms(query))
    matches = {
        key: wanted.intersection(terms(row["text"])) for key, row in items.items()
    }
    matches = {key: hits for key, hits in matches.items() if hits}
    counts = Counter(anchor for hits in matches.values() for anchor in hits)
    anchors = sorted(counts, key=lambda anchor: (counts[anchor], -len(anchor), anchor))[:16]
    ids = sorted(matches, key=lambda key: (-len(matches[key]), key))
    return {anchor: [key for key in ids if anchor in matches[key]][:TOP] for anchor in anchors}


def _graphrag(items, anchors):
    from graphrag.data_model.entity import Entity
    from graphrag.data_model.relationship import Relationship
    from graphrag.data_model.text_unit import TextUnit
    from graphrag.query.structured_search.local_search.mixed_context import LocalSearchMixedContext

    # Links describe witnessed co-occurrence, never a generated or inferred fact.
    matches = defaultdict(list)
    entities = []
    for anchor, keys in anchors.items():
        entities.append(Entity(id=anchor, short_id=anchor, title=anchor, text_unit_ids=keys))
        for key in keys:
            matches[key].append(anchor)
    edges = defaultdict(list)
    for key, names in matches.items():
        for source, target in combinations(sorted(names), 2):
            edges[source, target].append(key)
    links = [
        Relationship(
            id=str(i), short_id=str(i), source=source, target=target, text_unit_ids=keys,
        )
        for i, ((source, target), keys) in enumerate(edges.items())
    ]

    class ContextBudget:
        # The published evidence still has its own char cap. No tokenizer download here.
        @staticmethod
        def num_tokens(text):
            return len(text)

    context = LocalSearchMixedContext(
        entities, None, None,
        text_units=[TextUnit(id=key, short_id=key, text=items[key]["text"]) for key in matches],
        relationships=links, tokenizer=ContextBudget(),
    )
    # This is GraphRAG's source-unit ranker; the rest of LocalSearch invokes an LLM.
    _, data = context._build_text_unit_context(entities, max_context_tokens=50000)
    sources = data.get("sources")
    return sources["id"].tolist()[:TOP] if sources is not None and "id" in sources else []


def _lightrag(items, anchors):
    from lightrag.utils import pick_by_weighted_polling

    # Also follow explicitly written code identifiers one hop, with the original chunks
    # on both sides of each link. Never use arbitrary text as a generated entity.
    code_ids = {
        key: {
            token.casefold() for token in re.findall(
                r"`([A-Za-z_]\w{2,63})`", row["text"],
            )
        }
        for key, row in items.items()
    }
    direct = {key for keys in anchors.values() for key in keys}
    nearby = Counter(token for key in direct for token in code_ids[key] if token not in anchors)
    branches = list(anchors.values())
    for token in sorted(nearby, key=lambda token: (-nearby[token], token))[:8]:
        keys = [
            key for key in sorted(code_ids) if key not in direct and token in code_ids[key]
        ][:TOP]
        if keys:
            branches.append(keys)
    seen, groups = set(), []
    for branch in branches:
        groups.append({"sorted_chunks": [key for key in branch if key not in seen]})
        seen.update(branch)
    return pick_by_weighted_polling(groups, TOP)[:TOP]


def rank(engine, rows, query, vector):
    items = {str(row["id"]): row for row in rows}
    if not items:
        return [], None
    def by_id(keys):
        return [items[key] for key in dict.fromkeys(keys) if key in items]

    try:
        semantic = None
        if engine == "llamaindex":
            ids = _llamaindex(items, query)
        elif engine == "pageindex":
            ids = _pageindex(items, query)
        else:
            anchors = _anchors(items, query)
            if engine == "graphrag":
                ids = _graphrag(items, anchors) if anchors else []
            elif engine == "lightrag":
                ids = _lightrag(items, anchors) if anchors else []
            else:
                raise ValueError("unknown retrieval engine")
        return by_id(ids), by_id(semantic) if semantic is not None else None
    except ImportError as exc:
        raise BusinessError("material_retriever_unavailable", "课程检索引擎未安装。") from exc
    except (RuntimeError, KeyError, TypeError, ValueError) as exc:
        raise BusinessError("material_retriever_failed", "课程检索引擎未能完成本次检索。") from exc
