from typing import Literal, Self
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import Field, model_validator

from leornian.modules.knowledge.course_engines import (
    PARSERS,
    RETRIEVERS,
    CourseEngineOption,
    Parser,
    Retriever,
    enabled,
    options,
)
from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError


class MaterialPolicy(Contract):
    parser: Parser | Literal["auto"] = "auto"
    parser_priority: list[Parser] = Field(default_factory=list, max_length=5)
    fallback: bool = True
    ocr: Literal["auto", "off"] = "auto"
    formula_table: Literal["auto", "off"] = "auto"
    chunk_strategy: Literal["structure", "fixed"] = "structure"
    chunk_size: int = Field(default=1200, ge=256, le=2000)
    retrieval: Literal["auto", "lexical", "hybrid"] = "auto"
    retriever: Retriever = "native"
    index_mode: Literal["auto", "lexical", "hybrid"] = "auto"
    recall_count: int = Field(default=40, ge=1, le=40)
    rerank: Literal["auto", "off", "required"] = "auto"
    rerank_count: int = Field(default=12, ge=1, le=80)
    prefer_existing: bool = True
    auto_supplement: bool = True

    @model_validator(mode="after")
    def unique_priority(self) -> Self:
        if len(set(self.parser_priority)) != len(self.parser_priority):
            raise ValueError("Parser priority must contain unique entries")
        return self


class PolicyPatch(MaterialPolicy):
    expected_revision: int = Field(ge=0)


class MaterialIndexRequest(Contract):
    goal_id: UUID
    document_id: UUID
    document_revision: int = Field(ge=1)
    expected_revision: int = Field(ge=0)


class PolicyImpact(Contract):
    reparse_documents: int = 0
    rebuild_documents: int = 0


class PolicySettings(Contract):
    revision: int
    policy: MaterialPolicy
    impact: PolicyImpact = Field(default_factory=PolicyImpact)


class MaterialCapabilities(Contract):
    parsers: list[CourseEngineOption]
    retrievers: list[CourseEngineOption]
    embedding: bool
    ocr: bool
    rerank: bool
    pgvector: bool
    effective_retrieval: Literal["hybrid", "lexical"]
    docling_tables: Literal[
        "disabled", "missing_dependencies", "missing_weights", "insufficient_memory", "ready",
    ] = "disabled"


class IndexStatus(Contract):
    documents: int
    lexical: int
    vector: int
    waiting_config: int
    blocked_unknown: int


def pgvector_available(connection):
    return connection.execute(
        "SELECT EXISTS(SELECT FROM pg_extension WHERE extname='vector') "
        "AND to_regtype('vector') IS NOT NULL "
        "AND EXISTS (SELECT FROM pg_attribute WHERE attrelid='knowledge.material_chunks'::regclass "
        "AND attname='exact_embedding' AND NOT attisdropped) AS enabled"
    ).fetchone()["enabled"]


class MaterialPolicies:
    def __init__(self, connection):
        self.db = connection

    def read(self, actor):
        row = self.db.execute(
            "SELECT parser,retriever,policy,revision FROM knowledge.course_material_engines "
            "WHERE actor_id=%s", (actor.id,),
        ).fetchone()
        if not row:
            return PolicySettings(revision=0, policy=MaterialPolicy())
        policy = MaterialPolicy.model_validate({
            "parser": row["parser"], **row["policy"], "retriever": row["retriever"],
        })
        return PolicySettings(revision=row["revision"], policy=policy)

    def prepare_index(self, actor, session_digest, request, mode):
        from leornian.modules.knowledge.intake import MaterialIntake
        from leornian.modules.knowledge.intake_contracts import MaterialDemandInput
        from leornian.modules.knowledge.materials import Materials

        settings = self.read(actor)
        if settings.revision != request.expected_revision:
            raise BusinessError("stale_version", "Material settings changed.")
        version = Materials(self.db).require_use(
            actor, request.document_id, request.document_revision, "indexing",
            goal_id=request.goal_id,
        )
        if version.processing_state != "parsed":
            raise BusinessError("material_quality_pending", "Complete the source extraction first.")
        intake = MaterialIntake(self.db)
        active = self.db.execute(
            "SELECT id FROM knowledge.material_jobs WHERE actor_id=%s AND document_id=%s "
            "AND document_revision=%s AND state NOT IN ('cancelled','ready') "
            "AND (state='blocked_unknown' OR phase='indexing') "
            "ORDER BY (state='blocked_unknown') DESC,created_at LIMIT 1",
            (actor.id, request.document_id, request.document_revision),
        ).fetchone()
        if active:
            return intake.job(actor, active["id"])
        key = (
            f"rag-index:{request.document_id}:{request.document_revision}:"
            f"{settings.revision}:{mode}"
        )
        demand = intake.ensure_consumer_demand(
            actor, key, MaterialDemandInput(
                goal_id=request.goal_id, purpose="indexing", scope_mode="whole_source",
                index_mode=mode,
            ),
        )
        job = intake.prepare_revision(
            actor, session_digest, demand.id, request.document_id, request.document_revision
        )
        self.db.execute(
            "UPDATE knowledge.material_jobs SET chunk_policy=%s "
            "WHERE id=%s AND chunk_policy IS NULL",
            (Jsonb({
                "size": settings.policy.chunk_size, "strategy": settings.policy.chunk_strategy,
            }), job.id),
        )
        return job

    def save(self, actor, patch):
        current = self.read(actor)
        if current.revision != patch.expected_revision:
            raise BusinessError("stale_version", "Material settings changed. Reload and retry.")
        update = patch.model_dump(exclude_unset=True, exclude={"expected_revision"})
        policy = MaterialPolicy.model_validate({**current.policy.model_dump(), **update})
        changed = {key for key in update if getattr(current.policy, key) != update[key]}
        if not changed:
            return current
        if (
            "parser" in changed and policy.parser != "auto"
            and not enabled(PARSERS[policy.parser][2])
        ):
            raise BusinessError("precondition_failed", "Parser unavailable.")
        if "retriever" in changed and not enabled(RETRIEVERS[policy.retriever][2]):
            raise BusinessError("precondition_failed", "Retriever unavailable.")
        row = self.db.execute(
            "INSERT INTO knowledge.course_material_engines AS e(actor_id,parser,retriever,policy) "
            "VALUES (%s,%s,%s,%s) ON CONFLICT(actor_id) DO UPDATE SET parser=EXCLUDED.parser,"
            "retriever=EXCLUDED.retriever,policy=EXCLUDED.policy,revision=e.revision+1 "
            "WHERE e.revision=%s RETURNING revision",
            (actor.id, "builtin" if policy.parser == "auto" else policy.parser, policy.retriever,
             Jsonb(policy.model_dump(exclude={"retriever"})), current.revision),
        ).fetchone()
        if not row:
            raise BusinessError("stale_version", "Material settings changed. Reload and retry.")
        parse = changed & {"parser", "parser_priority", "fallback", "ocr", "formula_table"}
        rebuild = changed & {"index_mode", "chunk_strategy", "chunk_size"}
        impact = PolicyImpact()
        if parse or rebuild:
            counts = self.db.execute(
                "SELECT count(*) AS total,count(*) FILTER (WHERE v.format=ANY(%s)) AS files "
                "FROM knowledge.documents d JOIN knowledge.document_versions v "
                "ON v.document_id=d.id AND v.revision=d.latest_revision WHERE d.actor_id=%s",
                (["pdf", "docx", "pptx", "xlsx", "png", "jpeg", "jpg", "webp"], actor.id),
            ).fetchone()
            impact = PolicyImpact(
                reparse_documents=counts["files"] if parse else 0,
                rebuild_documents=counts["total"] if rebuild else counts["files"],
            )
        return PolicySettings(revision=row["revision"], policy=policy, impact=impact)

    def capabilities(self, actor, models):
        from leornian.modules.knowledge.docling_tables import installation

        policy = self.read(actor).policy
        return MaterialCapabilities(
            parsers=options(PARSERS), retrievers=options(RETRIEVERS),
            pgvector=pgvector_available(self.db), **models,
            docling_tables=installation()[0],
            effective_retrieval="hybrid" if models["embedding"] and (
                policy.retrieval == "hybrid"
                or (policy.retrieval == "auto" and policy.index_mode != "lexical")
            ) else "lexical",
        )

    def status(self, actor):
        counts = self.db.execute(
            "SELECT count(DISTINCT d.id) AS documents,"
            "count(DISTINCT d.id) FILTER (WHERE b.space->>'mode'='lexical') AS lexical,"
            "count(DISTINCT d.id) FILTER (WHERE b.id IS NOT NULL AND "
            "b.space->>'mode' IS DISTINCT FROM 'lexical') AS vector "
            "FROM knowledge.documents d JOIN knowledge.document_permissions p "
            "ON p.document_id=d.id AND p.document_revision=d.latest_revision "
            "LEFT JOIN knowledge.material_index_builds b "
            "ON b.document_id=d.id AND b.document_revision=d.latest_revision AND b.state='indexed' "
            "AND EXISTS (SELECT FROM knowledge.material_jobs j WHERE j.id=b.job_id "
            "AND j.state<>'cancelled') WHERE d.actor_id=%s AND p.status='allowed' "
            "AND (p.use_until IS NULL OR p.use_until>now()) "
            "AND (p.retain_until IS NULL OR p.retain_until>now())", (actor.id,),
        ).fetchone()
        jobs = self.db.execute(
            "SELECT count(*) FILTER (WHERE state='waiting_config') AS waiting_config,"
            "count(*) FILTER (WHERE state='blocked_unknown') AS blocked_unknown FROM ("
            "SELECT state FROM knowledge.material_jobs WHERE actor_id=%s UNION ALL "
            "SELECT status FROM knowledge.material_searches WHERE actor_id=%s) AS tasks",
            (actor.id, actor.id),
        ).fetchone()
        return IndexStatus(**counts, **jobs)
