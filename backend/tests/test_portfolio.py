import json
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from test_generated_lessons import execute
from test_generated_lessons import lesson_setup as lesson_setup

from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.bootstrap.learning_evidence import portfolio_suggestion
from leornian.entrypoints.api import create_app
from leornian.modules.assessment.portfolio import evaluate_portfolio
from leornian.modules.assessment.portfolio_contracts import PortfolioOpinion
from leornian.modules.learning.portfolio import PortfolioService
from leornian.modules.tutor.contracts import PlanningInput, TeachingFocus


def test_portfolio_keeps_provenance_across_nodes_and_confirmed_revisions(
    database, workflow, session, lesson_setup,
):
    tutor, settings, plan, _, conversation, document = lesson_setup
    client = TestClient(create_app(settings))
    path = f"/v1/plans/{plan.id}/portfolio"
    save = f"{path}/versions"
    assert client.get(path).status_code == 401
    client.headers["Authorization"] = "Bearer " + session.token
    assert client.get(path).status_code == 404
    tutor.confirm_plan(session.token, plan.id, 1)
    assert client.get(path).json()["versions"] == []
    first = {
        "plan_revision": 1, "node_key": "paths", "parent_version_id": None,
        "title": "目录说明", "content": "    print('路径')\n", "sources": "目录样本 A",
    }
    headers = {"Idempotency-Key": str(uuid4())}
    assert client.post(save, json={**first, "content": "   "}, headers=headers).status_code == 422
    missing = client.post(save, json={**first, "node_key": "absent"}, headers=headers)
    assert missing.status_code == 404
    original = client.post(save, json=first, headers=headers).json()
    assert original["version"] == 1 and original["content"] == first["content"]
    assert original["assistance"] == original["scope"] == "unknown"
    detail = f"/v1/portfolio/versions/{original['id']}"
    other = {"Authorization": "Bearer " + workflow.create_session("Other learner").token}
    assert client.get(detail, headers=other).status_code == 404
    assert client.get(path, headers=other).status_code == 404
    assert client.post(save, json=first, headers=other | headers).status_code == 404

    request = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text="Add a presentation node", expected_revision=1),
    )
    document["nodes"].append({
        "key": "present", "title": "Explain the results", "objective": "Describe each path.",
        "estimated_minutes": 15, "prerequisite_keys": ["paths"], "source_refs": [],
    })
    execute(tutor, settings, request.run_id, document)
    tutor.confirm_plan(session.token, plan.id, 2)
    assert client.post(save, json=first, headers=headers).json() == original
    stale_run = client.post(f"{detail}/runs", json={"command_id": str(uuid4())})
    assert stale_run.status_code == 409 and stale_run.json()["code"] == "stale_version"
    second = {
        **first, "parent_version_id": original["id"], "content": "目录中包含两份题记。",
        "decisions": "仅引用题记可辨认的部分", "verification": "逐字比对两份录入",
        "assistance": "ai_assisted", "assistance_details": "AI 整理转写",
        "scope": "simulation",
    }
    key = {"Idempotency-Key": str(uuid4())}
    assert client.post(save, json=second, headers=key).status_code == 409
    second.update(plan_revision=2, node_key="present")
    assert client.post(save, json=second, headers=headers).status_code == 409
    newer = client.post(save, json=second, headers=key).json()
    assert all(newer[field] == value for field, value in second.items())
    third = {
        **first, "plan_revision": 2, "parent_version_id": newer["id"],
        "reused_version_id": str(uuid4()),
    }
    reuse = {"Idempotency-Key": str(uuid4())}
    assert client.post(save, json=third, headers=reuse).status_code == 404
    third["reused_version_id"] = original["id"]
    latest = client.post(save, json=third, headers=reuse).json()
    assert latest["parent_version_id"] == newer["id"]
    assert latest["reused_version_id"] == original["id"]
    history = client.get(path).json()
    assert history["plan_revision"] == 2
    assert [v["version"] for v in history["versions"]] == [3, 2, 1]
    assert all("content" not in v for v in history["versions"])
    assert client.get(detail).json() == original
    with database.transaction(snapshot=True) as connection:
        service = PortfolioService(connection)
        current = service.history(session.actor, plan.id).versions[0]
        assert service.get_version(session.actor, current.id).model_dump(mode="json") == latest
    assert client.delete(f"/v1/goals/{plan.goal_id}").status_code == 200
    assert client.get(path).status_code == client.get(detail).status_code == 404
    assert client.post(save, json=third, headers=reuse).status_code == 404


def test_portfolio_serializes_retries_and_competing_edits(session, lesson_setup):
    tutor, settings, plan, *_ = lesson_setup
    tutor.confirm_plan(session.token, plan.id, 1)
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    url = f"/v1/plans/{plan.id}/portfolio/versions"
    draft = {
        "plan_revision": 1, "node_key": "paths", "parent_version_id": None,
        "title": "目录", "content": "第一稿",
    }

    def submit(key):
        return client.post(url, json=draft, headers={"Idempotency-Key": key})

    with ThreadPoolExecutor(max_workers=2) as pool:
        key = str(uuid4())
        first, retry = pool.map(submit, [key, key])
        assert first.status_code == retry.status_code == 200
        assert first.json() == retry.json()
        draft.update(parent_version_id=first.json()["id"], content="第二稿")
        writes = list(pool.map(submit, [str(uuid4()), str(uuid4())]))
    assert sorted(response.status_code for response in writes) == [200, 409]
    assert len(client.get(f"/v1/plans/{plan.id}/portfolio").json()["versions"]) == 2


def test_review_binds_version_and_rubric_without_awarding_independent_credit(
    database, workflow, session, lesson_setup,
):
    tutor, settings, plan, *_ = lesson_setup
    tutor.confirm_plan(session.token, plan.id, 1)
    client = TestClient(create_app(settings))
    assert client.get("/v1/competency-frameworks").status_code == 401
    client.headers["Authorization"] = "Bearer " + session.token
    catalog = client.get("/v1/competency-frameworks").json()
    assert any(d["id"] == "humanities.source" and d["version"] == "1" for d in catalog)
    path = f"/v1/plans/{plan.id}/portfolio/versions"
    draft = {
        "plan_revision": 1, "node_key": "paths", "parent_version_id": None,
        "title": "目录说明", "content": "列出每个子目录", "assistance": "independent",
        "scope": "simulation", "verification": "上版附注仅作自述",
    }
    first = client.post(path, json=draft, headers={"Idempotency-Key": str(uuid4())}).json()
    url = f"/v1/portfolio/versions/{first['id']}/review"
    assert client.get(url).json() is None
    keys = [{"Idempotency-Key": str(uuid4())} for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = list(pool.map(
            lambda h: client.post(url, json={"level": "stage"}, headers=h), keys,
        ))
    assert [r.status_code for r in requests] == [202, 202]
    current = requests[0].json()
    assert current == requests[1].json() and current["status"] == "queued"
    assert client.post(url, json={"level": "course"}, headers=keys[1]).status_code == 409
    other = {"Authorization": "Bearer " + workflow.create_session("Other learner").token}
    assert client.get(url, headers=other).status_code == 404
    assert client.post(url, json={"level": "stage"}, headers=other | keys[0]).status_code == 404
    newer = {**draft, "parent_version_id": first["id"], "content": "列出所有直接子项",
             "verification": "已对照样本", "assistance": "ai_assisted"}
    second = client.post(path, json=newer, headers={"Idempotency-Key": str(uuid4())}).json()
    reply = {
        "summary": "范围过窄", "next_step": "补充普通文件的情况",
        "checks": [{"index": 1, "verdict": "revise", "evidence": "每个子目录",
                    "feedback": "漏掉了普通文件"}],
    }
    sent, = execute(tutor, settings, UUID(current["run_id"]), reply)
    data = json.loads(sent["messages"][-1]["content"])
    assert data["current"]["content"] == first["content"] and "previous" not in data
    assert data["requirements"][0]["criterion"] == plan.latest.document.nodes[0].objective
    assert client.get(url).json()["status"] == "revision_needed"
    assert client.post(url, json={"level": "course"}, headers={
        "Idempotency-Key": str(uuid4()),
    }).status_code == 409
    focus = TeachingFocus(kind="node", plan_id=plan.id, expected_plan_revision=1, node_key="paths")
    with database.transaction(snapshot=True) as conn:
        assert portfolio_suggestion(conn, session.actor, focus) is None
    url = f"/v1/portfolio/versions/{second['id']}/review"
    accepted = client.post(url, json={"level": "course"}, headers={
        "Idempotency-Key": str(uuid4()),
    }).json()
    reply = {
        "summary": "作品覆盖了目录下的直接子项", "next_step": "自行核对空目录",
        "checks": [{"index": index, "verdict": "met", "evidence": "所有直接子项",
                    "feedback": "明确了范围"} for index in (2, 1)],
    }
    sent, = execute(tutor, settings, UUID(accepted["run_id"]), reply)
    assert "Never require proof of study time" in sent["messages"][0]["content"]
    assert "duration of an audio recording" in sent["messages"][0]["content"]
    data = json.loads(sent["messages"][-1]["content"])
    assert data["previous"]["content"] == first["content"]
    assert "上版附注仅作自述" not in str(data)
    assert data["current"]["content"] == second["content"]
    result = client.get(url, params={"level": "course"}).json()
    assert result["status"] == "accepted" and len(result["checks"]) == 2
    with database.transaction(snapshot=True) as conn:
        assert portfolio_suggestion(conn, session.actor, focus) == {
            "version": 2, "next_step": reply["next_step"],
        }
    profile = client.get(f"/v1/plan-revisions/{plan.latest.id}/learning-profile").json()
    dimensions = {d["dimension"]: d for d in profile["nodes"][0]["dimensions"]}
    assert "已满足作品标准" in dimensions["outcome"]["summary"]
    assert dimensions["independence"]["evidence"] == []
    assert not workflow.snapshot(session.token).node_progress


def test_review_cannot_pass_on_missing_or_prior_version_quotes():
    rule = {"node_key": "sources", "competency": "辨析来源", "criterion": "引用原文"}
    check = {"index": 1, "verdict": "met", "evidence": "上一稿", "feedback": "有引用"}
    answer = {"summary": "通过", "next_step": "下一章"}
    for quote in ("上一稿", ""):
        opinion = PortfolioOpinion(**answer, checks=[dict(check, evidence=quote)])
        result = evaluate_portfolio([rule], "本版", opinion)
        assert result.status == "insufficient_evidence" and result.checks[0].evidence == ""
        assert result.summary != answer["summary"] and result.next_step != answer["next_step"]
    with pytest.raises(ValueError, match="criterion"):
        evaluate_portfolio([rule, rule], "本版", PortfolioOpinion(**answer, checks=[check, check]))


def test_unknown_portfolio_review_is_never_resent(session, lesson_setup):
    tutor, settings, plan, *_ = lesson_setup
    tutor.confirm_plan(session.token, plan.id, 1)
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    first = client.post(f"/v1/plans/{plan.id}/portfolio/versions", json={
        "plan_revision": 1, "node_key": "paths", "parent_version_id": None,
        "title": "目录说明", "content": "列出直接子项",
    }, headers={"Idempotency-Key": str(uuid4())}).json()
    url = f"/v1/portfolio/versions/{first['id']}/review"

    def request():
        return client.post(url, json={"level": "stage"}, headers={
            "Idempotency-Key": str(uuid4()),
        }).json()

    def timeout(request):
        raise httpx.ReadTimeout("Response not observed.", request=request)

    started = request()
    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(timeout))
    AgentLoop(tutor, gateway).run(UUID(started["run_id"]))
    blocked = request()
    assert blocked["status"] == "blocked_unknown"
    assert blocked["run_id"] == started["run_id"]
