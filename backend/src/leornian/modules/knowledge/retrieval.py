import math
import re
from uuid import uuid4, uuid5

from psycopg.types.json import Jsonb

from leornian.modules.knowledge.material_contracts import MaterialRef
from leornian.modules.knowledge.materials import Materials, digest
from leornian.modules.knowledge.policy import MaterialPolicies, pgvector_available
from leornian.modules.knowledge.retrieval_contracts import (
    MaterialCoverage,
    MaterialEvidence,
    MaterialSelection,
)
from leornian.shared_kernel.errors import BusinessError

CHUNK_CHARS = 1200
CONTEXT_CHARS = 16_000
QUERY_FILLERS = frozenset(
    "a an the and are as at be by can did do does for from how i in is it of on or should "
    "that this to was were what when where which why with would".split()
)


def terms(text):
    values = re.findall(r"[a-z_][a-z_0-9]*|\d+|[\u4e00-\u9fff]+", text.casefold())
    result = set()
    for value in values:
        if "\u4e00" <= value[0] <= "\u9fff":
            result.update(value[i : i + 2] for i in range(max(1, len(value) - 1)))
        else:
            result.add(value)
    return sorted(result)


def index_terms(text):
    # Keep the full identifier and its words, including headings joined by PDF text extraction.
    separated = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|_+", " ", text)
    return " ".join(sorted(set(terms(text)) | set(terms(separated))))


def lexical_query(query):
    """De-emphasize question scaffolding while retaining exact API names and chapter titles."""
    words = terms(query)
    identifiers = re.findall(r"[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)+", query, flags=re.ASCII)
    identifiers.extend(re.findall(r"(?<=\s)[A-Z][a-z]+\b(?= trait| class| type)", query))
    identifiers.extend(re.findall(r"(?<!\w)--[a-z][a-z0-9-]+", query))
    titles = re.findall(r"《([^《》\n]{1,120})》", query)
    focus = terms(" ".join([*identifiers, *titles]))
    meaningful = [word for word in words if word in focus or word not in QUERY_FILLERS]
    return meaningful or words, focus


def prioritize_literals(rows, query):
    """An explicit work title names its own section, not every nested section."""
    titles = set(re.findall(r"《([^《》\n]{1,120})》", query))
    decimals = set(re.findall(r"(?<!\d)\d+\.\d+(?!\d)", query))
    if not titles and not decimals:
        return rows

    def priority(row):
        section = row["section_path"]
        named = bool(section and section[-1] in titles)
        body = named and row["text"].strip().lstrip("# ").strip() != section[-1]
        numbers = decimals and decimals.issubset(re.findall(r"\d+\.\d+", row["text"]))
        return named, body, bool(numbers)

    return sorted(rows, key=priority, reverse=True)


def planning_evidence_rows(rows, query, *, engine="native"):
    """Read introductions and relevant representative text before planning a curriculum."""
    documents = {}
    for row in rows:
        documents.setdefault((row["document_id"], row["document_revision"]), []).append(row)
    wanted = set(terms(query))
    engine_rank = {}
    if engine != "native":
        from leornian.modules.knowledge.course_retrievers import rank

        ranked, _ = rank(engine, rows, query, None)
        engine_rank = {row["id"]: i for i, row in enumerate(ranked)}
    selected = set()
    for parts in documents.values():
        if len(parts) <= 4 or (
            sum(row.get("kind") != "heading" for row in parts) <= 4
            and sum(len(row["text"]) for row in parts) <= CHUNK_CHARS
        ):
            selected.update(row["id"] for row in parts)
            continue
        selected.add(parts[0]["id"])
        body = next(
            (row for row in parts if row.get("kind") in {"paragraph", "code", "table"}),
            parts[0],
        )
        selected.add(body["id"])
        ranked = sorted(
            parts,
            key=lambda row: (
                engine_rank.get(row["id"], len(engine_rank)),
                -len(wanted & set(terms(" ".join(row["section_path"]) + " " + row["text"]))),
                row["ordinal"], str(row["id"]),
            ),
        )
        selected.update(row["id"] for row in ranked[:2])
    return [row for row in rows if row["id"] in selected]


def ranges(text, *, size=CHUNK_CHARS, kind="paragraph", strategy="structure"):
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if strategy == "structure" and end < len(text):
            newline = text.rfind("\n", start + size // 2, end)
            if newline > start:
                end = newline + 1
            elif kind == "paragraph":
                boundary = max(
                    text.rfind(mark, start + size // 2, end)
                    for mark in ("。", "！", "？", ". ", "! ", "? ", "；")
                )
                if boundary > start:
                    end = boundary + 1
        yield start, end
        start = end


def coverage(facets, evidence, *, excluded=0):
    facts = []
    for facet in facets:
        required = set(terms(facet))
        support = [item.ref for item in evidence if required and required <= set(terms(item.text))]
        facts.append(
            {
                "facet": facet,
                "status": "text_supported" if support else "missing",
                "evidence": support,
            }
        )
    missing = [f["facet"] for f in facts if not f["evidence"]]
    return MaterialCoverage(
        status="unavailable"
        if not evidence
        else "sufficient"
        if not missing
        else "partial"
        if len(missing) < len(facets)
        else "insufficient",
        required=facts,
        missing_facets=missing,
        excluded_for_capacity=excluded,
    )


class Retrieval:
    def __init__(self, connection):
        self.connection = connection

    def require_bound_selection(self, actor, goal_id, purpose, ref, binding_id, revision):
        row = self.connection.execute(
            "SELECT scope FROM knowledge.material_selections WHERE id=%s AND actor_id=%s "
            "AND goal_id=%s AND purpose=%s",
            (ref.selection_id, actor.id, goal_id, purpose),
        ).fetchone()
        request = row["scope"].get("request", {}) if row else {}
        if (
            request.get("binding_id") != str(binding_id)
            or request.get("expected_binding_revision") != revision
        ):
            raise BusinessError("source_not_current", "Selected slice has another binding origin.")
        Materials(self.connection).read_refs(actor, goal_id, purpose, [ref])
        return ref

    def require_frozen_selection(self, actor, goal_id, purpose, ref, required_refs):
        row = self.connection.execute(
            "SELECT scope FROM knowledge.material_selections WHERE id=%s AND actor_id=%s "
            "AND goal_id=%s AND purpose=%s",
            (ref.selection_id, actor.id, goal_id, purpose),
        ).fetchone()
        request = row["scope"].get("request", {}) if row else {}

        def key(value):
            return value.model_copy(update={"selection_id": None}).model_dump_json()

        frozen = request.get("required_refs") or []
        if {key(MaterialRef(**value)) for value in frozen} != {
            key(value) for value in required_refs
        } or not frozen:
            raise BusinessError("source_not_current", "Selection has another frozen source scope.")
        Materials(self.connection).read_refs(actor, goal_id, purpose, [ref])
        return ref

    def purge_goal_coverage(self):
        searches = self.connection.execute(
            "UPDATE knowledge.material_searches s SET status='cancelled',"
            "error_code='material_retention_expired',lease_token=NULL,lease_until=NULL "
            "WHERE s.error_code IS DISTINCT FROM 'material_retention_expired' "
            "AND EXISTS (SELECT 1 FROM knowledge.material_goal_coverage_parts part "
            "WHERE part.search_id=s.id) AND EXISTS ("
            "SELECT 1 FROM knowledge.material_index_builds b "
            "JOIN knowledge.document_permissions p ON p.document_id=b.document_id "
            "AND p.document_revision=b.document_revision "
            "WHERE s.scope->'build_ids' @> jsonb_build_array(b.id::text) "
            "AND p.retain_until<now()) RETURNING s.id",
        ).fetchall()
        ids = [search["id"] for search in searches]
        if not ids:
            return []
        runs = self.connection.execute(
            "UPDATE knowledge.material_goal_coverage_parts SET state='purged',result=NULL "
            "WHERE search_id=ANY(%s) RETURNING run_id", (ids,),
        ).fetchall()
        self.connection.execute(
            "UPDATE knowledge.material_selections SET query=NULL,facets='[]',coverage=%s "
            "WHERE scope->'request'->>'demand_id' IN (SELECT request->>'demand_id' "
            "FROM knowledge.material_searches WHERE id=ANY(%s))",
            (
                Jsonb({
                    "status": "unavailable", "basis": "semantic-goal-evidence.v1",
                    "required": [], "missing_facets": [], "semantic_quality": "not_certified",
                    "excluded_for_capacity": 0,
                }),
                ids,
            ),
        )
        return [run["run_id"] for run in runs if run["run_id"]]

    def purge_retained(self):
        from leornian.modules.knowledge.updates import MaterialUpdates

        update_operations = MaterialUpdates(self.connection).purge_retained()
        review_operations = self.connection.execute(
            "UPDATE knowledge.material_change_reviews r SET result=NULL,"
            "status='cancelled',error_code='material_retention_expired',"
            "lease_token=NULL,lease_until=NULL FROM knowledge.material_change_checks c "
            "WHERE r.check_id=c.id AND r.error_code IS DISTINCT FROM "
            "'material_retention_expired' AND EXISTS ("
            "SELECT 1 FROM knowledge.document_permissions p WHERE p.document_id=c.document_id "
            "AND p.document_revision IN (c.baseline_revision,c.candidate_revision) "
            "AND p.retain_until<now()) RETURNING r.operation_id",
        ).fetchall()
        part_operations = self.connection.execute(
            "UPDATE knowledge.material_change_review_parts p SET result=NULL,status='purged' "
            "FROM knowledge.material_change_reviews r WHERE p.review_id=r.id "
            "AND r.error_code='material_retention_expired' AND p.status<>'purged' "
            "RETURNING p.operation_id",
        ).fetchall()
        self.connection.execute(
            "UPDATE knowledge.material_parse_parts p SET parsed=NULL,state='purged' "
            "FROM knowledge.material_uploads u WHERE p.upload_id=u.id "
            "AND u.retain_until<now() AND p.state<>'purged'",
        )
        self.connection.execute(
            "UPDATE knowledge.material_repair_attempts a SET issues='[]' "
            "FROM knowledge.material_jobs j WHERE a.job_id=j.id AND j.retain_until<now()",
        )
        self.connection.execute(
            "UPDATE knowledge.material_selection_parts p SET refs='[]',status='purged' "
            "FROM knowledge.material_searches s WHERE p.search_id=s.id AND s.status='cancelled' "
            "AND s.error_code='material_retention_expired'",
        )
        builds = self.connection.execute(
            "SELECT b.id FROM knowledge.material_index_builds b "
            "JOIN knowledge.document_permissions p ON p.document_id=b.document_id "
            "AND p.document_revision=b.document_revision "
            "WHERE p.retain_until<now() AND b.state<>'purged' FOR UPDATE OF b",
        ).fetchall()
        operations = self.connection.execute(
            "SELECT o.id FROM knowledge.material_operations o "
            "JOIN knowledge.material_jobs j ON j.id=o.job_id WHERE j.retain_until<now()",
        ).fetchall()
        for build in builds:
            self.connection.execute(
                "UPDATE knowledge.material_chunks SET text=NULL,lexemes=NULL,embedding=NULL "
                "WHERE build_id=%s",
                (build["id"],),
            )
            self.connection.execute(
                "UPDATE knowledge.material_index_builds SET state='purged' WHERE id=%s",
                (build["id"],),
            )
            operations.extend(
                self.connection.execute(
                    "SELECT o.id FROM knowledge.material_search_operations o "
                    "JOIN knowledge.material_searches s ON s.id=o.search_id "
                    "WHERE s.scope->'build_ids' @> jsonb_build_array(%s::text)",
                    (str(build["id"]),),
                ).fetchall()
            )
            self.connection.execute(
                "UPDATE knowledge.material_selections SET query=NULL "
                "WHERE scope->'build_ids' @> jsonb_build_array(%s::text)",
                (str(build["id"]),),
            )
        return update_operations + [op["id"] for op in operations] + [
            op["operation_id"] for op in review_operations if op["operation_id"]
        ] + [op["operation_id"] for op in part_operations if op["operation_id"]]

    def build(self, actor, job, space):
        materials = Materials(self.connection)
        version = materials.require_use(
            actor, job["document_id"], job["document_revision"], "indexing"
        )
        if version.processing_state != "parsed" and not materials.permits_partial_text(
            job, version,
        ):
            raise BusinessError("material_quality_pending", "The extracted text needs repair.")
        row = self.connection.execute(
            "SELECT * FROM knowledge.material_index_builds WHERE job_id=%s AND document_id=%s "
            "AND document_revision=%s AND space=%s FOR UPDATE",
            (job["id"], version.document_id, version.revision, Jsonb(space)),
        ).fetchone()
        if row:
            return row
        build_id = uuid4()
        inserted = self.connection.execute(
            "INSERT INTO knowledge.material_index_builds"
            "(id,actor_id,job_id,document_id,document_revision,space) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (job_id,document_id,document_revision,space) DO NOTHING RETURNING id",
            (build_id, actor.id, job["id"], version.document_id, version.revision, Jsonb(space)),
        ).fetchone()
        if not inserted:
            return self.connection.execute(
                "SELECT * FROM knowledge.material_index_builds WHERE job_id=%s AND document_id=%s "
                "AND document_revision=%s AND space=%s FOR UPDATE",
                (job["id"], version.document_id, version.revision, Jsonb(space)),
            ).fetchone()
        chunk_policy = job.get("chunk_policy")
        if not chunk_policy:
            policy = MaterialPolicies(self.connection).read(actor).policy
            chunk_policy = self.connection.execute(
                "UPDATE knowledge.material_jobs SET chunk_policy=coalesce(chunk_policy,%s) "
                "WHERE id=%s RETURNING chunk_policy",
                (Jsonb({"size": policy.chunk_size, "strategy": policy.chunk_strategy}), job["id"]),
            ).fetchone()["chunk_policy"]
        after, ordinal = -1, 0
        prepared = job.get("prepared_scope") or {}
        readable = set(prepared["pages"]) if prepared.get("basis") == "readable-pages.v1" else None
        while True:
            page = materials.blocks(
                actor, version.document_id, version.revision, "indexing", after=after, limit=100
            )
            for block in page.blocks:
                if readable is not None and block.source_page not in readable:
                    continue
                for start, end in ranges(block.text, kind=block.kind, **chunk_policy):
                    text = block.text[start:end]
                    self.connection.execute(
                        "INSERT INTO knowledge.material_chunks"
                        "(id,build_id,ordinal,block_id,span_start,span_end,"
                        "content_digest,text,lexemes) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,"
                        "setweight(to_tsvector('simple',%s),'A') || to_tsvector('simple',%s))",
                        (
                            uuid5(build_id, str(ordinal)),
                            build_id,
                            ordinal,
                            block.id,
                            block.ref.span.start + start,
                            block.ref.span.start + end,
                            digest(text),
                            text,
                            index_terms(text),
                            index_terms(" ".join(block.section_path)),
                        ),
                    )
                    ordinal += 1
            if page.next_after is None:
                break
            after = page.next_after
        if ordinal == 0:
            raise BusinessError("material_quality_pending", "No usable text was extracted.")
        if space.get("mode") != "lexical":
            self.reuse_embeddings(actor, build_id, version, space)
        return self.connection.execute(
            "SELECT * FROM knowledge.material_index_builds WHERE id=%s", (build_id,)
        ).fetchone()

    def reuse_embeddings(self, actor, build_id, version, space):
        sources = self.connection.execute(
            "SELECT b.id,b.document_revision FROM knowledge.material_index_builds b "
            "JOIN knowledge.material_jobs j ON j.id=b.job_id "
            "JOIN knowledge.material_demands d ON d.id=j.demand_id "
            "WHERE b.actor_id=%s AND b.document_id=%s AND b.document_revision<=%s "
            "AND b.space=%s AND b.state='indexed' AND b.id<>%s "
            "AND j.state<>'cancelled' AND d.status<>'cancelled' "
            "AND j.demand_revision=d.revision ORDER BY b.document_revision DESC,b.id",
            (actor.id, version.document_id, version.revision, Jsonb(space), build_id),
        ).fetchall()
        for source in sources:
            try:
                Materials(self.connection).require_use(
                    actor, version.document_id, source["document_revision"], "indexing",
                    goal_id=version.goal_id,
                )
            except BusinessError as error:
                if error.code != "source_not_current":
                    raise
                continue
            # Copy only exact inputs in the same space; the new chunk keeps its own locator.
            self.connection.execute(
                "UPDATE knowledge.material_chunks target SET embedding=source.embedding,"
                "reused_from_chunk_id=source.id FROM ("
                "SELECT DISTINCT ON (content_digest,text) id,content_digest,text,embedding "
                "FROM knowledge.material_chunks WHERE build_id=%s AND embedding IS NOT NULL "
                "AND text IS NOT NULL ORDER BY content_digest,text,ordinal) source "
                "WHERE target.build_id=%s AND target.embedding IS NULL "
                "AND target.content_digest=source.content_digest AND target.text=source.text",
                (source["id"], build_id),
            )
        if not self.pending(build_id):
            self.publish_index(build_id)

    def pending(self, build_id, *, limit=10):
        return self.connection.execute(
            "SELECT id,text FROM (SELECT DISTINCT ON (c.content_digest,c.text,"
            "CASE WHEN j.chunk_policy IS NULL THEN c.id END) c.id,c.text,c.ordinal "
            "FROM knowledge.material_chunks c JOIN knowledge.material_index_builds b "
            "ON b.id=c.build_id JOIN knowledge.material_jobs j ON j.id=b.job_id "
            "WHERE c.build_id=%s AND c.embedding IS NULL "
            "ORDER BY c.content_digest,c.text,CASE WHEN j.chunk_policy IS NULL THEN c.id END,"
            "c.ordinal) AS inputs ORDER BY ordinal LIMIT %s",
            (build_id, limit),
        ).fetchall()

    def unaffected_refs(self, builds, findings, *, planning_query=None, chunk_ids=None):
        if chunk_ids == []:
            return []
        rows = self.connection.execute(
            "SELECT c.id,c.ordinal,c.block_id,c.span_start,c.span_end,c.text,c.content_digest,"
            "b.document_id,b.document_revision,db.section_path,db.kind "
            "FROM knowledge.material_chunks c "
            "JOIN knowledge.material_index_builds b ON b.id=c.build_id "
            "JOIN knowledge.document_blocks db ON db.id=c.block_id "
            "WHERE b.id=ANY(%s) AND c.text IS NOT NULL "
            + ("AND c.id=ANY(%s::uuid[]) " if chunk_ids is not None else "")
            + "ORDER BY b.document_id,b.document_revision,c.ordinal,c.id",
            ([build["id"] for build in builds], *([chunk_ids] if chunk_ids is not None else [])),
        ).fetchall()
        refs, clean_rows = {}, []
        for row in rows:
            ref = MaterialRef(
                document_id=row["document_id"], document_revision=row["document_revision"],
                block_id=row["block_id"],
                span={"start": row["span_start"], "end": row["span_end"]},
                content_digest=row["content_digest"],
            )
            if not any(finding.affects(ref) for finding in findings):
                refs[row["id"]] = ref
                clean_rows.append(row)
        if planning_query is not None:
            clean_rows = planning_evidence_rows(clean_rows, planning_query)
        return list({
            refs[row["id"]].model_dump_json(): refs[row["id"]] for row in clean_rows
        }.values())

    def embed(self, build_id, chunks, vectors):
        for chunk, vector in zip(chunks, vectors, strict=True):
            norm = math.hypot(*vector)
            self.connection.execute(
                "UPDATE knowledge.material_chunks c SET embedding=%s,"
                "reused_from_chunk_id=CASE WHEN c.id<>source.id THEN source.id END "
                "FROM knowledge.material_chunks source WHERE source.id=%s "
                "AND source.build_id=%s AND c.build_id=source.build_id AND c.embedding IS NULL "
                "AND c.content_digest=source.content_digest AND c.text=source.text",
                ([v / norm for v in vector], chunk["id"], build_id),
            )
        if not self.pending(build_id):
            self.publish_index(build_id)

    def publish_index(self, build_id):
        build = self.connection.execute(
            "SELECT id,state,space FROM knowledge.material_index_builds WHERE id=%s FOR UPDATE",
            (build_id,),
        ).fetchone()
        if build["state"] == "indexed":
            return
        semantic = build["space"].get("mode") != "lexical"
        sample = self.connection.execute(
            "SELECT text,embedding FROM knowledge.material_chunks WHERE build_id=%s "
            "AND text IS NOT NULL AND (length(lexemes)>0 OR %s) ORDER BY ordinal LIMIT 1",
            (build_id, semantic),
        ).fetchone()
        if sample and (not semantic or sample["embedding"]):
            query = " ".join(terms(sample["text"])[:6])
            hits = self.candidates([build], query, vector=sample["embedding"] if semantic else None)
            if hits and all(digest(hit["text"]) == hit["content_digest"] for hit in hits):
                self.connection.execute(
                    "UPDATE knowledge.material_index_builds SET state='indexed' WHERE id=%s",
                    (build_id,),
                )
                return
        raise BusinessError("material_quality_pending", "候选索引未能检索到可核对的原文。")

    def scope(self, actor, demand, binding=None, *, historical=False):
        return self._scope(
            actor, demand.goal_id, demand.purpose, binding,
            latest_only=not binding and not historical,
        )

    def reference_builds(self, actor, goal_id):
        return self._scope(actor, goal_id, "reference", None, latest_only=True, local_only=True)

    def _scope(self, actor, goal_id, purpose, binding, *, latest_only=False, local_only=False):
        candidates = self.connection.execute(
            "SELECT b.*,v.source_url,j.state AS job_state FROM knowledge.material_index_builds b "
            "JOIN knowledge.material_jobs j ON j.id=b.job_id "
            "JOIN knowledge.material_demands origin ON origin.id=j.demand_id "
            "JOIN knowledge.documents d ON d.id=b.document_id "
            "JOIN knowledge.document_versions v ON v.document_id=b.document_id "
            "AND v.revision=b.document_revision "
            "WHERE b.actor_id=%s AND d.goal_id=%s AND b.state='indexed' "
            "AND j.state<>'cancelled' AND origin.status<>'cancelled' "
            "AND j.demand_revision=origin.revision "
            "AND (NOT %s OR d.latest_revision=b.document_revision) "
            "AND (NOT %s OR (b.space->>'mode'='lexical' AND (j.state='ready' OR "
            "(j.state='waiting_config' AND j.phase='indexing')))) "
            "ORDER BY b.created_at,b.id",
            (actor.id, goal_id, latest_only, local_only),
        ).fetchall()
        result = []
        for build in candidates:
            if binding and not any(
                (r.document_id, r.document_revision)
                == (build["document_id"], build["document_revision"])
                for r in binding.refs
            ):
                continue
            try:
                Materials(self.connection).require_use(
                    actor,
                    build["document_id"],
                    build["document_revision"],
                    purpose,
                    goal_id=goal_id,
                )
            except BusinessError as error:
                if error.code != "source_not_current":
                    raise
                continue
            result.append(build)
        return result

    def candidates(self, builds, query, *, vector=None, binding=None, engine="native", limit=40):
        if not builds:
            return []
        # Repeated imports of one revision may have several equivalent published builds.
        ids = list({
            (b.get("document_id", b["id"]), b.get("document_revision")): b["id"]
            for b in builds
        }.values())
        query_terms, focus = lexical_query(query)
        tsquery = " | ".join("'" + term + "'" for term in query_terms) or "'__empty__'"
        projection = (
            "SELECT c.id,c.ordinal,c.block_id,c.span_start,c.span_end,c.text,c.content_digest,"
            "b.document_id,b.document_revision,v.title,v.source_url,"
            "db.source_page,db.section_path,db.ordinal AS document_ordinal "
        )
        metadata = (
            "JOIN knowledge.material_index_builds b ON b.id=c.build_id "
            "JOIN knowledge.document_versions v ON v.document_id=b.document_id "
            "AND v.revision=b.document_revision "
            "JOIN knowledge.document_blocks db ON db.id=c.block_id "
        )
        scope = "WHERE c.build_id=ANY(%s) AND c.text IS NOT NULL "
        args = [ids]
        if binding:
            scope += (
                "AND EXISTS (SELECT FROM unnest(%s::uuid[],%s::int[],%s::int[]) "
                "AS r(block_id,lo,hi) WHERE r.block_id=c.block_id AND r.lo<c.span_end "
                "AND r.hi>c.span_start) "
            )
            args.extend([
                [ref.block_id for ref in binding.refs], [ref.span.start for ref in binding.refs],
                [ref.span.end for ref in binding.refs],
            ])
        source = projection + "FROM knowledge.material_chunks c " + metadata + scope
        if not binding and engine in {"native", "llamaindex"}:
            order = ""
            params = [*args, tsquery]
            if focus:
                order = "(c.lexemes @@ plainto_tsquery('simple',%s)) DESC,"
                params.append(" ".join(focus))
            rows = self.connection.execute(
                source + "AND c.lexemes @@ to_tsquery('simple',%s) "
                f"ORDER BY {order}(c.lexemes @@ plainto_tsquery('simple',%s)) DESC,"
                "ts_rank(c.lexemes,to_tsquery('simple',%s)) DESC,c.ordinal,c.id LIMIT %s",
                [*params, " ".join(query_terms), tsquery, limit],
            ).fetchall()
        else:
            rows = self.connection.execute(source + "ORDER BY c.id", args).fetchall()
        if binding:
            rows = self.bound_ranges(rows, binding.refs)
            if rows:
                ranks = self.connection.execute(
                    "SELECT ordinal,ts_rank(to_tsvector('simple',text),"
                    "to_tsquery('simple',%s)) AS rank FROM unnest(%s::text[]) "
                    "WITH ORDINALITY AS fragments(text,ordinal)",
                    (tsquery, [" ".join(terms(r["text"])) for r in rows]),
                ).fetchall()
                scores = {r["ordinal"] - 1: r["rank"] for r in ranks}
                rows = [
                    row for _, row in sorted(
                        enumerate(rows), key=lambda item: (-scores[item[0]], str(item[1]["id"]))
                    )
                ]
        lexical = rows
        if binding or engine == "native":
            wanted = set(query_terms)
            section_terms = set(focus or wanted)
            prose = (not binding and not focus and query.isascii()
                     and all(word.isalpha() for word in wanted))
            chinese = (vector is None and not binding and not focus and len(wanted) > 1
                       and all(not word.isascii() for word in wanted))
            lexical = []
            coverage_scores = {}
            for row in rows:
                words = set(index_terms(row["text"]).split())
                matches = wanted.intersection(words)
                if not matches and (
                    binding or not wanted
                    or not section_terms <= set(terms(" ".join(row["section_path"])))
                ):
                    continue
                lexical.append(row)
                # Prefer passages covering several requested English words, allowing
                # regular plurals while retaining the exact index order for ties.
                if prose:
                    coverage_scores[row["id"]] = sum(
                        word in words or (len(word) >= 4 and word + "s" in words)
                        for word in wanted if len(word) > 1
                    )
                elif chinese:
                    # Without semantic ranking, break coverage ties using bounded
                    # repetition. The stored lexemes are deduplicated.
                    repeats = sum(
                        min(3, row["text"].count(word)) for word in matches
                    ) if len(matches) > 1 else 0
                    coverage_scores[row["id"]] = (len(matches), repeats)
            if prose or chinese:
                lexical.sort(key=lambda row: coverage_scores[row["id"]], reverse=True)
        if engine != "native":
            from leornian.modules.knowledge.course_retrievers import rank

            lexical, _ = rank(engine, rows, query, None)
        semantic = []
        if vector is not None:
            # The parent vector ranks a bound slice. Only the permitted text leaves this method.
            if len(vector) <= 16_000 and pgvector_available(self.connection):
                eligible = "c.embedding_size=%s AND c.exact_embedding IS NOT NULL"
                distance = "c.exact_embedding <=> %s::float8[]::vector"
            else:
                eligible = "cardinality(c.embedding)=%s"
                distance = (
                    "(SELECT -sum(a*b)/nullif(sqrt(sum(a*a)*sum(b*b)),0) "
                    "FROM unnest(c.embedding,%s::float8[]) AS pairs(a,b))"
                )
            # Apply authorized scope before distance ranking. Resolve document metadata
            # only for the small nearest set, preserving the same deterministic tie order.
            semantic = self.connection.execute(
                "WITH nearest AS MATERIALIZED ("
                f"SELECT c.id,{distance} AS distance FROM knowledge.material_chunks c "
                + scope + f"AND {eligible} ORDER BY distance,c.id DESC LIMIT %s) "
                + projection + "FROM nearest n JOIN knowledge.material_chunks c ON c.id=n.id "
                + metadata + "ORDER BY n.distance,c.id DESC",
                [vector, *args, len(vector), limit],
            ).fetchall()
            if binding:
                semantic = self.bound_ranges(semantic, binding.refs)
        fused, values = {}, {}
        for sequence in (lexical[:limit], semantic[:limit]):
            for rank, row in enumerate(sequence, 1):
                key = row["id"]
                fused[key] = fused.get(key, 0) + 1 / (60 + rank)
                values[key] = row
        ranked = [values[key] for key in sorted(fused, key=lambda k: (-fused[k], str(k)))]
        return prioritize_literals(ranked, query) if engine == "native" else ranked

    @staticmethod
    def bound_ranges(rows, refs):
        by_block = {}
        for ref in refs:
            key = (ref.document_id, ref.document_revision, ref.block_id)
            by_block.setdefault(key, []).append(ref)
        selected = []
        for row in rows:
            key = (row["document_id"], row["document_revision"], row["block_id"])
            for ref in by_block.get(key, []):
                start = max(ref.span.start, row["span_start"])
                end = min(ref.span.end, row["span_end"])
                if start >= end:
                    continue
                text = row["text"][start - row["span_start"]:end - row["span_start"]]
                selected.append({
                    **row,
                    "id": row["id"] if (start, end) == (row["span_start"], row["span_end"])
                    else uuid5(row["id"], f"{start}:{end}"),
                    "span_start": start,
                    "span_end": end,
                    "text": text,
                    "content_digest": digest(text),
                })
        return selected

    @staticmethod
    def evidence(row, selection_id=None):
        return MaterialEvidence(
            ref=MaterialRef(
                document_id=row["document_id"],
                document_revision=row["document_revision"],
                block_id=row["block_id"],
                span={"start": row["span_start"], "end": row["span_end"]},
                content_digest=row["content_digest"],
                selection_id=selection_id,
            ),
            text=row["text"],
            title=row["title"],
            source_url=row["source_url"],
            source_page=row["source_page"],
            section_path=row["section_path"],
        )

    def select(self, actor, demand, query, mode, rows, scope, selection_id=None, *, planning=False):
        selection_id = selection_id or uuid4()
        evidence, remaining, excluded = [], CONTEXT_CHARS, 0
        for row in rows:
            if len(row["text"]) > remaining:
                excluded += 1
                continue
            evidence.append(self.evidence(row, selection_id))
            remaining -= len(row["text"])
        report = coverage(demand.required_facets, evidence, excluded=excluded)
        if planning:
            # This certifies a retrieved batch, not whole-route teaching coverage.
            report = report.model_copy(update={
                "basis": "planning-batch-evidence.v1",
                "status": "sufficient" if evidence else "unavailable",
                "lexical_coverage": report.required,
                "missing_facets": [],
                "synopsis": "\n\n".join(item.text for item in evidence)[:4000] or None,
            })
        self.connection.execute(
            "INSERT INTO knowledge.material_selections"
            "(id,actor_id,goal_id,demand_id,purpose,query,facets,mode,refs,coverage,scope) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                selection_id,
                actor.id,
                demand.goal_id,
                demand.id,
                demand.purpose,
                query,
                Jsonb(demand.required_facets),
                mode,
                Jsonb([item.ref.model_dump(mode="json") for item in evidence]),
                Jsonb(report.model_dump(mode="json")),
                Jsonb(scope),
            ),
        )
        return self.selection(actor, selection_id)

    def reuse_goal_selection(self, actor, demand, binding=None, *, build_ids=None,
                             reusable_nodes=None, topics=()):
        """Reuse a checked task or its explicitly supported topics within the same stage."""
        if not MaterialPolicies(self.connection).read(actor).policy.prefer_existing:
            return None
        fields = (
            "language", "language_version", "framework",
            "framework_version", "plan_id", "plan_revision",
        )
        target = demand.model_dump(mode="json")
        required = {key: target[key] for key in fields if target.get(key) is not None}
        rows = self.connection.execute(
            "SELECT s.*,d.specification AS demand_spec,d.consumer_ref AS origin_consumer "
            "FROM knowledge.material_selections s "
            "JOIN knowledge.material_demands d ON d.id=s.demand_id "
            "WHERE s.actor_id=%s AND s.goal_id=%s AND s.purpose=%s "
            "AND s.coverage->>'status'='sufficient' "
            "AND s.coverage->>'basis' IN "
            "('semantic-goal-evidence.v1','planning-batch-evidence.v1',"
            "'route-planning-evidence.v1') "
            "AND s.scope ? 'coverage_root_id' "
            "AND s.demand_id<>%s AND d.specification @> %s "
            "AND (COALESCE(d.specification->>'preparation','complete')='complete')=%s "
            "AND ((d.specification->>'node_key' IS NOT DISTINCT FROM %s::text "
            "AND d.specification->>'goal_text' IS NOT DISTINCT FROM %s::text) "
            "OR d.specification->>'node_key'=ANY(%s::text[])) "
            "ORDER BY s.created_at DESC,s.id LIMIT 20",
            (actor.id, demand.goal_id, demand.purpose, demand.id, Jsonb(required),
             demand.preparation == "complete", demand.node_key, demand.goal_text,
             list(reusable_nodes or {})),
        ).fetchall()
        for row in rows:
            if any(row["demand_spec"].get(key) != target.get(key) for key in fields):
                continue
            origin = row["demand_spec"].get("node_key")
            narrow = row["demand_spec"].get("goal_text") != target.get("goal_text")
            if origin != target.get("node_key"):
                prior_topics = (reusable_nodes or {}).get(origin)
                if (binding or row["scope"].get("request", {}).get("binding_id")
                        or not prior_topics or not topics
                        or not (row["origin_consumer"] or "").startswith("node-material:")
                        or row["coverage"]["basis"] != "semantic-goal-evidence.v1"):
                    continue
                if narrow:
                    before = "\n".join(prior_topics)
                    after = "\n".join(topics)
                    original = row["demand_spec"]["goal_text"]
                    if (row["scope"].get("node_checklist") != list(dict.fromkeys(prior_topics))
                            or not set(topics) <= set(prior_topics)
                            or not original.startswith(before)
                            or after + original[len(before):] != demand.goal_text):
                        continue
            elif narrow:
                continue
            if binding and (
                row["scope"].get("request", {}).get("binding_id") != str(binding.id)
                or row["scope"].get("request", {}).get(
                    "expected_binding_revision",
                ) != binding.revision
            ):
                continue
            try:
                selected = self.selection(actor, row["id"])
            except BusinessError as error:
                if error.code in {"source_not_current", "not_found", "stale_version"}:
                    continue
                raise
            if not selected.evidence:
                continue
            builds = build_ids if build_ids is not None else {
                str(item["id"]) for item in self.scope(actor, demand, binding)
            }
            if not set(row["scope"].get("build_ids", ())) <= builds:
                continue
            if narrow:
                row = self.narrow_node_selection(row, selected, topics, demand)
                if not row:
                    continue
            selection_id = uuid4()

            def retarget(value, target_id=selection_id):
                if isinstance(value, list):
                    return [retarget(item) for item in value]
                if isinstance(value, dict):
                    return {
                        key: str(target_id) if key == "selection_id" and item else retarget(item)
                        for key, item in value.items()
                    }
                return value

            scope = {
                **row["scope"], "reused_selection_id": str(row["id"]),
                "request": {
                    **row["scope"]["request"], "demand_id": str(demand.id),
                    "expected_demand_revision": demand.revision,
                },
            }
            self.connection.execute(
                "INSERT INTO knowledge.material_selections"
                "(id,actor_id,goal_id,demand_id,purpose,query,facets,mode,refs,coverage,scope) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (selection_id, actor.id, demand.goal_id, demand.id, demand.purpose,
                 row["query"], Jsonb(row["facets"]), row["mode"], Jsonb(retarget(row["refs"])),
                 Jsonb(retarget(row["coverage"])), Jsonb(scope)),
            )
            return self.selection(actor, selection_id)
        return None

    @staticmethod
    def narrow_node_selection(row, selected, topics, demand):
        required = {item.facet: item for item in selected.coverage.required
                    if item.status == "supported" and item.evidence}
        checklist = list(dict.fromkeys(topics))
        if not required.keys() >= set(checklist):
            return None
        facets = [required[topic] for topic in checklist]
        refs = {ref.model_copy(update={"selection_id": None}).model_dump_json()
                for facet in facets for ref in facet.evidence}
        evidence = [item for item in selected.evidence
                    if item.ref.model_copy(update={"selection_id": None}).model_dump_json() in refs]
        if len(evidence) != len(refs):
            return None
        report = MaterialCoverage(
            status="sufficient", basis=selected.coverage.basis, required=facets,
            missing_facets=[], lexical_coverage=coverage([demand.goal_text], evidence).required,
            reviewed_parts=selected.coverage.reviewed_parts,
        )
        query = "\n".join(checklist)[:4000]
        scope = {key: value for key, value in row["scope"].items() if not key.startswith("node_")}
        scope.update(node_checklist=checklist, node_topics=checklist, node_carried={})
        scope["request"] = {
            **scope["request"], "query": query,
            "required_refs": [item.ref.model_copy(update={"selection_id": None})
                              .model_dump(mode="json") for item in evidence],
        }
        return {
            **row, "query": query, "facets": [demand.goal_text], "scope": scope,
            "refs": [item.ref.model_dump(mode="json") for item in evidence],
            "coverage": report.model_dump(mode="json"),
        }

    def selection(self, actor, selection_id):
        row = self.connection.execute(
            "SELECT * FROM knowledge.material_selections WHERE id=%s AND actor_id=%s",
            (selection_id, actor.id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "Material selection not found.")
        refs = [MaterialRef(**r) for r in row["refs"]]
        blocks = Materials(self.connection).read_refs(actor, row["goal_id"], row["purpose"], refs)
        evidence = []
        for block in blocks:
            version = Materials(self.connection).version(
                actor, block.ref.document_id, block.ref.document_revision
            )
            evidence.append(
                MaterialEvidence(
                    ref=block.ref,
                    text=block.text,
                    title=version.title,
                    source_url=version.source_url,
                    source_page=block.source_page,
                    section_path=block.section_path,
                )
            )
        return MaterialSelection(
            id=row["id"],
            demand_id=row["demand_id"],
            mode=row["mode"],
            coverage=row["coverage"],
            evidence=evidence,
            created_at=row["created_at"],
        )
