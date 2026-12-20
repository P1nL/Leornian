import io
import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from openpyxl import Workbook

from leornian.agent_runtime.gateway import ModelProtocolError
from leornian.agent_runtime.policies import estimate_tokens
from leornian.agent_runtime.usage_view import receipt_tokens, summary
from leornian.modules.knowledge.file_parser import extract_file
from leornian.modules.knowledge.materials import digest
from leornian.platform.material_models import MaterialModelGateway


def test_cohere_rerank_full_set_and_usage_without_inventing_totals():
    g = MaterialModelGateway(
        SimpleNamespace(
            operation="rerank",
            protocol="cohere_v2",
            model="chosen-by-user",
            base_url="https://example.org/v2",
            timeout=30,
        )
    )
    wire, policy = g.request(query="iteration", texts=["one", "two"])
    assert (
        g.endpoint.endswith("/v2/rerank")
        and wire["documents"] == ["one", "two"]
        and wire["top_n"] == 2
    )
    response = json.dumps(
        {"results": [{"index": 1, "relevance_score": 0.8}, {"index": 0, "relevance_score": 0.1}]}
    )
    assert g.result(response, wire) == [1, 0] and g.validate(response) == {"ranked_count": 2}
    with pytest.raises(ModelProtocolError):
        g.result('{"results":[{"index":0,"relevance_score":1}]}', wire)
    row = dict(
        id=uuid4(),
        run_id=uuid4(),
        step=2,
        stage="review",
        status="result_recorded",
        request={"messages": [{"role": "user", "content": "private teaching text"}]},
        usage={
            "input_tokens": 20,
            "output_tokens": 3,
            "input_tokens_details": {"cached_tokens": 12},
        },
    )
    r = summary(row)
    assert r.tokens == {"input": 20, "output": 3, "cached_input": 12} and r.estimated_total == 23
    assert "private teaching text" not in r.model_dump_json()
    assert summary({**row, "usage": None}).estimated_total is None
    assert r.timing is None


@pytest.mark.parametrize(("usage", "expected"), [
    ({"completion_tokens_details": {"reasoning_tokens": 93}}, {"reasoning": 93}),
    ({"output_tokens_details": {"reasoning_tokens": 12}}, {"reasoning": 12}),
    ({"reasoning_tokens": 0, "cache_creation_input_tokens": 0}, {"reasoning": 0, "cache_write": 0}),
    ({"cache_creation_input_tokens": 64}, {"cache_write": 64}),
    ({"prompt_tokens": 100, "prompt_tokens_details": {"cache_write_tokens": 15,
                                                    "cached_tokens": 80}},
     {"input": 100, "cached_input": 80, "cache_write": 15}),
    ({"promptTokenCount": 100, "cachedContentTokenCount": 70, "candidatesTokenCount": 5},
     {"input": 100, "cached_input": 70, "output": 5}),
    ({"reasoning_tokens": False, "cache_creation_input_tokens": -1}, {}),
])
def test_receipt_preserves_reported_token_details(usage, expected):
    assert receipt_tokens(usage) == expected


def test_cache_reads_and_writes_are_not_double_counted_across_wire_dialects():
    counts = {"input_tokens": 20, "output_tokens": 5,
              "cache_read_input_tokens": 80, "cache_creation_input_tokens": 10}
    assert receipt_tokens(counts) == {
        "input": 110, "output": 5, "cached_input": 80, "cache_write": 10, "uncached_input": 20,
    }
    assert receipt_tokens({**counts, "prompt_tokens": 110}) == {
        "input": 110, "output": 5, "cached_input": 80, "cache_write": 10,
    }
    assert receipt_tokens({"prompt_cache_miss_tokens": 0}) == {"uncached_input": 0}
    assert receipt_tokens({"input_tokens": 10, "cache_read_input_tokens": 50}) == {
        "uncached_input": 10, "cached_input": 50,
    }


def test_context_estimates_partition_the_recorded_input_without_exposing_it():
    prior = {"role": "assistant", "content": "previous answer", "reasoning_content": "private"}
    tool_result = {"role": "tool", "tool_call_id": "id", "content": "private tool result"}
    tool_call = {"role": "assistant", "tool_calls": [{"function": {"arguments": "private args"}}]}
    tools = [{"function": {"name": "read", "description": "private schema"}}]
    request = {
        "tools": tools, "max_tokens": 90000, "model": "example",
        "messages": [
            {"role": "system", "content": "teach"},
            {"role": "system", "content": "Learning context (data): " + json.dumps({
                "materials": ["教材"], "history": {"learner_messages": ["早先的问题"]},
                "workspace": {"state": "private workspace"},
            }, ensure_ascii=False)},
            {"role": "user", "content": "old question"}, prior,
            {"role": "user", "content": '{"materials":"learner text, not a material"}'},
            tool_call, tool_result,
        ],
    }
    row = dict(id=uuid4(), run_id=uuid4(), step=3, stage="tutor.v1", status="result_recorded",
               request=request, usage={"input_tokens": 2000})
    result = summary(row)
    counts = result.estimated_context_tokens
    assert counts.instructions == estimate_tokens("teach")
    assert counts.materials == estimate_tokens(["教材"])
    assert counts.history == sum(map(estimate_tokens, [
        {"learner_messages": ["早先的问题"]}, request["messages"][2], prior,
    ]))
    assert counts.current_input == estimate_tokens(request["messages"][4]["content"])
    assert counts.tool_exchange == estimate_tokens(tool_call) + estimate_tokens(tool_result)
    assert counts.tool_definitions == estimate_tokens(tools)
    assert sum(counts.model_dump().values()) == estimate_tokens(
        {"messages": request["messages"], "tools": tools},
    )
    assert result.tokens == {"input": 2000}
    assert "private" not in result.model_dump_json() and "教材" not in result.model_dump_json()


@pytest.mark.parametrize(("stage", "envelope"), [
    ("tutor.v1", "turn"), ("delivery_review.v1", "turn_evidence"),
])
def test_scope_and_review_measure_only_their_own_evidence(stage, envelope):
    row = dict(id=uuid4(), run_id=uuid4(), step=1, stage=stage, status="unknown", usage=None)
    facts = {"materials": {"bound_materials": ["selected text"]}, "history": ["old"],
             "learner_messages": ["new"], "node": {"focus": "current node"}}
    request = {"messages": [{"role": "system", "content": "check"},
                            {"role": "user", "content": json.dumps({envelope: facts})}]}
    counts = summary({**row, "request": request}).estimated_context_tokens
    assert counts.materials == estimate_tokens(facts["materials"])
    assert counts.history == estimate_tokens(["old"])
    assert counts.current_input == estimate_tokens(["new"])
    purged = summary({**row, "request": {"model": "saved-model", "content_purged": True}})
    assert purged.estimated_context_tokens is None and purged.tokens == {}
    assert purged.status == "unknown"


def test_review_of_unprefixed_lesson_input_keeps_materials_out_of_current_input():
    payload = {"kind": "lesson", "actual_author_input": [
        {"role": "user", "content": json.dumps({"bound_materials": ["教材"]})},
        {"role": "user", "content": '{"materials":"my question"}'},
    ]}
    row = dict(id=uuid4(), run_id=uuid4(), step=2, stage="delivery_review.v1",
               status="result_recorded", usage={}, request={"messages": [
                   {"role": "system", "content": "Review the lesson."},
                   {"role": "user", "content": json.dumps(payload)},
               ]})
    counts = summary(row).estimated_context_tokens
    assert counts.materials == estimate_tokens(["教材"])
    assert counts.current_input == estimate_tokens('{"materials":"my question"}')


def test_workbook_as_material_preserves_formula_and_visible_sheet_only():
    book = Workbook()
    book.active.title = "示例"
    book.active.append(["说明", "=A2+1"])
    hidden = book.create_sheet("不公开")
    hidden.sheet_state = "hidden"
    hidden.append(["Private"])
    raw = io.BytesIO()
    book.save(raw)
    raw.seek(0)
    result = extract_file(raw.read(), "xlsx")
    assert [p["original_part"] for p in result["pages"]] == ["示例"]
    assert "=A2+1" in result["text"] and "Private" not in result["text"]


def test_printed_page_markers_require_consistent_edges_and_a_sequence():
    from leornian.modules.knowledge.file_parser import _confirmed_page_labels, _page_marker

    pages = [
        "开篇\n2",
        "正文\n第 6 页",
        "正文\n第 7 页",
        "正文\n第 8 页",
        "正文\nPage 3\n更多正文",
        "Page 15\n正文\nPage 2",
        "Page 24\n正文",
    ]
    assert _confirmed_page_labels([(i, _page_marker(t)) for i, t in enumerate(pages, 1)]) == {
        2: "6",
        3: "7",
        4: "8",
    }


def test_rank_report_rejects_wrong_version_and_future_memory(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "evaluations"))
    from memory_cutoff import classify, inputs, read_cases
    from retrieval_comparison import compare, load_dataset

    p = tmp_path / "qa.json"
    p.write_text(json.dumps([{"id": "q", "query": "bound", "gold": ["<=", "<"]}]))
    base = {"document_id": str(uuid4()), "document_revision": 1, "block_id": str(uuid4())}

    def hit(text, start=0):
        return {
            "text": text,
            "ref": {
                **base,
                "span": {"start": start, "end": start + len(text)},
                "content_digest": digest(text),
            },
        }

    a, b = hit("<="), hit("<", 3)
    wrong = {"text": a["text"], "ref": {**a["ref"], "document_revision": 2}}
    r = compare(
        load_dataset(p),
        {"q": [a, b]},
        {"old": {"q": [wrong, a, a], "absent": []}, "new": {"q": [a, b], "absent": [wrong]}},
        3,
        ["absent"],
    )
    assert r["runs"]["old"]["aggregate"]["recall@3"] == 0.5
    assert r["change_from_first"]["new"]["q"]["recall@3"] == 0.5
    assert r["runs"]["new"]["unexpected_hits"]["absent"] == 1
    cases = read_cases()
    assert len(cases) == 11
    c = next(c for c in cases if c["case_id"] == "cutoff-01")
    frame = inputs(c, "lexical", 800)
    assert [r["id"] for r in frame["history"]] == ["h1"]
    assert not ({"l3_snapshot", "evidence_ids", "expected_answer"} & frame.keys())
    assert (
        classify(c, {"answer": "Python", "abstained": False, "evidence_ids": ["h2"]}, ["h1"])
        == "misapplied"
    )
    when = frame["history"][0]["timestamp"]
    archive = {
        c["case_id"]: [
            {"id": "s1", "timestamp": when, "text": "Earlier", "source_ids": ["h1"]},
            {"id": "s2", "timestamp": when, "text": "Future leak", "source_ids": ["h2"]},
        ]
    }
    assert [r["id"] for r in inputs(c, "summary", 800, archive)["history"]] == ["s1"]


def test_provider_read_is_for_the_owned_operation_not_request_header():
    from leornian.agent_runtime.usage_view import known_completion
    from leornian.bootstrap.provider_lookup import lookup_stored

    config = SimpleNamespace(model_base_url="https://api.openai.com/v1", model_api_key="test")
    row = {
        "endpoint": config.model_base_url + "/chat/completions",
        "binding": {"operation": "chat"},
        "provider_request_id": "req-other",
        "response_body": '{"id":"chatcmpl-abc"}',
    }
    operation = known_completion(row)
    assert operation == "chatcmpl-abc"
    assert known_completion({**row, "response_body": "{}"}) is None
    from leornian.agent_runtime.streaming import CompletionStream

    observed_ids = []
    stream = CompletionStream(observe_id=observed_ids.append)
    for _ in range(2):
        stream.feed(b'data: {"id":"chatcmpl-abc","choices":[]}\n')
    with pytest.raises(ValueError):
        stream.body()
    assert observed_ids == ["chatcmpl-abc"]
    assert (
        known_completion({**row, "response_body": None, "provider_completion_id": observed_ids[0]})
        == operation
    )
    stream.feed(b'data: {"id":"chatcmpl-other","choices":[]}\n')
    assert known_completion({**row, "provider_completion_id": observed_ids[-1]}) is None
    assert (
        known_completion({**row, "endpoint": "https://elsewhere.example/v1/chat/completions"})
        is None
    )
    for code, identity, expected in [
        (200, operation, "found"),
        (200, "other", "unconfirmed"),
        (404, operation, "not_found_at_provider"),
    ]:

        def observed(request, code=code, identity=identity):
            assert (
                request.method == "GET" and request.url.path == "/v1/chat/completions/chatcmpl-abc"
            )
            return httpx.Response(code, json={"id": identity, "private": "hidden"})

        assert lookup_stored(config, operation, httpx.MockTransport(observed)) == expected


def test_named_external_sources_preserve_originals(tmp_path):
    import asyncio

    from leornian.entrypoints.linked_materials import (
        ima_note,
        margin_object,
        original_article,
        vault_refs,
    )
    from leornian.vendor.deeptutor.kiwix import KiwixClient

    raw = b"<pre>a = 1\n    b = 2</pre>"

    def serve(r):
        assert r.method == "GET" and r.url.path == "/raw/python-1/content/A/Loop"
        return httpx.Response(200, content=raw, headers={"content-type": "text/html"})

    k = KiwixClient("http://localhost:8080", "python-1", transport=httpx.MockTransport(serve))
    assert asyncio.run(original_article(k, "A/Loop")) == (raw, "html")
    assert margin_object(
        json.dumps({"objects": [{"object_id": "1", "excerpt": "  <=\n"}]}), "1"
    ) == (b"  <=\n", "text")
    with pytest.raises(ValueError):
        margin_object('{"objects":[],"deleted_ids":["1"]}', "1")
    (tmp_path / "Start.md").write_text("#study\n", encoding="utf8")
    (tmp_path / "Other.md").write_text("See [[Start|here]].", encoding="utf8")
    assert vault_refs(tmp_path, "Start.md") == {"backlinks": ["Other.md"], "tags": ["study"]}

    def ima(r):
        assert r.url.host == "ima.qq.com" and r.url.path.endswith("/get_doc_content")
        assert json.loads(r.content)["doc_id"] == "one"
        return httpx.Response(200, json={"retcode": 0, "data": {"content": "    pass\n"}})

    assert ima_note("one", "test", "test", httpx.MockTransport(ima)) == (b"    pass\n", "text")
