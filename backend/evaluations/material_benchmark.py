"""Benchmark actual indexed public readings using a disposable local leornian_test database."""

import argparse
import json
import os
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from evaluations.material_corpus import SOURCES, cases, locate, material
from leornian.agent_runtime.repository import Runs
from leornian.bootstrap.material_intake import MaterialIntakeWorkflow
from leornian.bootstrap.services import GoalWorkflow
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.knowledge.intake_contracts import MaterialDemandInput, MaterialTextJobInput
from leornian.modules.knowledge.material_contracts import TextMaterialImport
from leornian.modules.knowledge.retrieval import Retrieval
from leornian.modules.learning.contracts import GoalInput
from leornian.platform.config import Settings
from leornian.platform.database import Database
from leornian.platform.material_models import MaterialModelGateway
from leornian.platform.migrate import migrate
from leornian.platform.models import MaterialProbeConfiguration


def import_readings(db, texts):
    """The default study is local-only and requires neither credentials nor a model."""
    settings = Settings(
        database_url=db.url, model_configuration_mode="user", workspace_home="",
        workspace_owner_file="",
    )
    goals = GoalWorkflow(db)
    session = goals.create_session("Synthetic material benchmark")
    job = goals.submit(session.token, str(uuid4()), GoalInput(title="Public teaching readings"))
    with db.transaction(snapshot=True) as conn:
        row = conn.execute(
            "SELECT event_id FROM platform.outbox WHERE job_id=%s", (job.job_id,),
        ).fetchone()
    goals.process_goal(row["event_id"])
    goal = goals.job(session.token, job.job_id).result_ref
    intake = MaterialIntakeWorkflow(db, settings)
    for name, text in texts.items():
        demand = intake.create_demand(session.token, str(uuid4()), MaterialDemandInput(
            goal_id=goal, purpose="teaching", scope_mode="whole_source", index_mode="lexical",
        ))
        job = intake.submit_text(session.token, demand.id, str(uuid4()), MaterialTextJobInput(
            expected_demand_revision=1,
            material=TextMaterialImport(
                goal_id=goal, title=name, source_url=SOURCES[name], text=text,
                format="text" if name.startswith("py-") else "markdown",
                authorized_use=True, purposes=["reference", "teaching", "planning", "indexing"],
            ),
        ))
        for _ in range(4):
            intake.execute(job.id)
            job = intake.job(session.token, job.id)
            if job.state in {"ready", "blocked_unknown", "waiting_config", "cancelled"}:
                break
        if job.state != "ready":
            raise ValueError(f"{name}: {job.state} {job.reason_code}")
    return session.actor.id, goal


def summary(rows):
    count = len(rows)
    times = [row["ms"] for row in rows if "ms" in row]
    return {
        "queries": count,
        **{f"hits@{k}": sum(0 < (r["rank"] or 0) <= k for r in rows) for k in (1, 5, 10)},
        "verified": sum(row["verified"] for row in rows),
        **({
            "median_ms": round(median(times), 2),
            "p95_ms": round(quantiles(times, n=20, method="inclusive")[18], 2),
        } if len(times) > 1 else {}),
    }


def result(texts, case, evidence):
    return {
        "source": case[0], "line": case[1], "rank": locate(texts, case, evidence),
        "verified": len(evidence),
    }


def measure(retrieval, builds, texts, case, vector=None):
    start = perf_counter()
    rows = retrieval.candidates(builds, case[2], vector=vector)
    elapsed = (perf_counter() - start) * 1000
    evidence = [retrieval.evidence(row) for row in rows[:10]]
    return {**result(texts, case, evidence), "ms": round(elapsed, 2)}


def recorded_queries(conn, actor, goal):
    return {
        row["query"]: row for row in conn.execute(
            "SELECT s.request->>'query' AS query,s.status,s.selection_id,o.id,s.scope "
            "FROM knowledge.material_searches s JOIN knowledge.material_demands d "
            "ON d.id=(s.request->>'demand_id')::uuid "
            "JOIN knowledge.material_search_operations o ON o.search_id=s.id "
            "WHERE s.actor_id=%s AND d.goal_id=%s AND o.purpose='embedding' AND NOT o.retired "
            "AND s.request->>'mode'='hybrid' ORDER BY s.created_at",
            (actor.id, goal),
        )
    }


def evaluate(conn, owner, goal, texts):
    actor = Identity(PgIdentityStore(conn)).get_actor(owner)
    retrieval = Retrieval(conn)
    demand = MaterialDemandInput(
        goal_id=goal, purpose="teaching", required_facets=["study"],
    )
    builds = [
        row for row in retrieval.scope(actor, demand) if row["source_url"] in SOURCES.values()
    ]
    lexical = [row for row in builds if row["space"].get("mode") == "lexical"]
    if set(row["source_url"] for row in lexical) != set(SOURCES.values()):
        raise ValueError("Incomplete authorized public index")
    recorded = recorded_queries(conn, actor, goal)
    groups = {"lexical": [], "matched_lexical": [], "hybrid": [], "recorded_selection": []}
    unfinished = {}
    for case in cases(texts):
        groups["lexical"].append(measure(retrieval, lexical, texts, case))
        row = recorded.get(case[2])
        if not row:
            continue
        if row["status"] != "ready":
            unfinished[row["status"]] = unfinished.get(row["status"], 0) + 1
            continue
        call = Runs(conn).operation(row["id"])
        if call.status != "result_recorded":
            raise ValueError("Missing query embedding receipt")
        config = MaterialProbeConfiguration(**call.context_manifest["configuration"], api_key="")
        vector, = MaterialModelGateway(config).result(call.response_body, call.request)
        frozen = set(row["scope"]["build_ids"])
        selected = [build for build in builds if str(build["id"]) in frozen]
        if len(selected) != len(frozen):
            raise ValueError("A previously authorized material is no longer available")
        groups["matched_lexical"].append(measure(retrieval, selected, texts, case))
        groups["hybrid"].append(measure(retrieval, selected, texts, case, vector))
        evidence = retrieval.selection(actor, row["selection_id"]).evidence
        groups["recorded_selection"].append(result(texts, case, evidence[:10]))
    return {
        "actor": str(owner), "goal": str(goal), "unfinished": unfinished,
        "summary": {label: summary(rows) for label, rows in groups.items()}, "rows": groups,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--replay", type=UUID, nargs=2, metavar=("ACTOR", "GOAL"))
    args = parser.parse_args()
    url = os.environ["LEORNIAN_TEST_DATABASE_URL"]
    target = urlsplit(url)
    if target.hostname not in {"localhost", "127.0.0.1"} or target.path != "/leornian_test":
        parser.error("Use a dedicated local leornian_test database")
    texts = {name: material(args.root, name) for name in SOURCES}
    db = Database(url)
    if args.replay:
        owner, goal = args.replay
    else:
        migrate(url)
        owner, goal = import_readings(db, texts)
    with db.transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        data = evaluate(conn, owner, goal, texts)
    with args.report.open("x", encoding="utf-8") as output:
        json.dump(data, output, ensure_ascii=False, indent=2)
    print(json.dumps(data["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
