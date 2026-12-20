"""Personal learning surfaces share the main API's authentication and module owners."""

import re
from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends, Query
from fastapi.responses import Response

from leornian.agent_runtime.account_usage import AccountUsage, UsageReport
from leornian.agent_runtime.tools import CourseToolEntry, course_tool_catalog
from leornian.agent_runtime.usage_view import CallSummary, CourseCallUsage
from leornian.bootstrap.course_usage import CourseUsage
from leornian.bootstrap.learning_evidence import LearningEvidenceWorkflow
from leornian.bootstrap.note_suggestions import NoteSuggestions
from leornian.bootstrap.transcript_import import CourseTranscript, ImportedNotes, TranscriptImport
from leornian.modules.assessment.personal_practice import (
    ImportFile,
    ImportPreview,
    PersonalPractice,
    PersonalRecord,
    PracticeReceipt,
    PracticeResponse,
)
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.knowledge.course_engines import (
    CourseEngineChoices,
    CourseEngines,
    CourseEngineSettings,
)
from leornian.modules.knowledge.material_contracts import DocumentBlock, MaterialRef
from leornian.modules.knowledge.reader_marks import ReaderMark, ReaderMarks
from leornian.modules.learning.competencies import TeachingFramework
from leornian.modules.learning.personal_notes import (
    NoteDraft,
    NoteProposal,
    NoteSuggestion,
    NoteSuggestionInput,
    PersonalNotes,
    StudyNote,
    StudySchedule,
)
from leornian.modules.learning.progress import CourseProgress
from leornian.modules.tutor.course_capabilities import CourseCapabilities, Feature, FeatureSetting
from leornian.modules.tutor.handbook_evidence import changed_feedback_focus
from leornian.modules.tutor.solve_steps import CourseTask, SolveStep, SolveSteps, TaskChange
from leornian.modules.tutor.teaching_style import (
    OPTIONS,
    StyleDimension,
    StyleEdit,
    StyleInput,
    TeachingStyle,
)
from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.anki import render_anki_export
from leornian.vendor.deeptutor.word import markdown_to_docx


class Chapter(Contract):
    section_path: list[str]
    ordinal: int
    source_page: int | None


class JournalDay(Contract):
    day: date
    kind: str
    total: int


class DebugTrace(Contract):
    turn_id: UUID
    conversation_id: UUID
    mode: str
    basis: str
    quote: str
    condition: str


class DebugDefault(Contract):
    condition: str
    mode: Literal["hint", "example", "wait"]
    basis: Literal["stated", "inferred"]
    turn_ids: list[UUID]


class ProposalView(NoteProposal):
    state: str
    generated: bool = False


class PublishedNoteSource(Contract):
    turn_id: UUID
    question: str
    reply: str


class Feedback(Contract):
    turn_id: UUID
    value: Literal["helped", "not_helped", "unsure"]


class FeedbackRow(Feedback):
    question: str
    conversation_id: UUID


class ProviderObservation(Contract):
    call_id: UUID
    observation: Literal["found", "not_found_at_provider", "unconfirmed"]


def install(app, database, bearer, material_files, settings):
    token_type = Annotated[str, Depends(bearer)]
    suggestions = NoteSuggestions(database, settings)

    def call(token, owner, action, *args, write=False, **kwargs):
        with database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection, serialize_actor=write)).authenticate(token)
            return getattr(owner(connection), action)(actor, *args, **kwargs)

    def file(body, mime, filename):
        return Response(
            body,
            media_type=mime,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @app.get("/v1/course-material-engines", response_model=CourseEngineSettings)
    def material_engines(token: token_type):
        return call(token, CourseEngines, "view")

    @app.put("/v1/course-material-engines", response_model=CourseEngineSettings)
    def save_material_engines(data: CourseEngineChoices, token: token_type):
        return call(token, CourseEngines, "save", data, write=True)

    @app.get("/v1/course-capabilities", response_model=dict[Feature, bool])
    def course_capabilities(token: token_type):
        return call(token, CourseCapabilities, "current")

    @app.get("/v1/course-tools", response_model=list[CourseToolEntry])
    def course_tools(token: token_type):
        with database.transaction(snapshot=True) as connection:
            Identity(PgIdentityStore(connection)).authenticate(token)
        return course_tool_catalog()

    @app.put("/v1/course-capabilities/{feature}", response_model=dict[Feature, bool])
    def change_course_capability(feature: Feature, data: FeatureSetting, token: token_type):
        return call(token, CourseCapabilities, "change", feature, data, write=True)

    @app.post("/v1/personal-practice/preview", response_model=ImportPreview)
    def preview_import(data: ImportFile, token: token_type):
        with database.transaction(snapshot=True) as conn:
            Identity(PgIdentityStore(conn)).authenticate(token)
        return PersonalPractice.parse(data)

    @app.post("/v1/personal-practice/import", response_model=ImportPreview)
    def import_questions(data: ImportFile, token: token_type):
        parsed = preview_import(data, token)
        return call(token, PersonalPractice, "save", parsed, data.filename, write=True)

    @app.get("/v1/personal-practice", response_model=list[PersonalRecord])
    def personal_practice(
        token: token_type,
        wrong: bool = False,
        favorites: bool = False,
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
        tag: str = Query("", max_length=100),
        source: str = Query("", max_length=255),
    ):
        return call(
            token,
            PersonalPractice,
            "records",
            wrong=wrong,
            favorites=favorites,
            offset=offset,
            limit=limit,
            tag=tag,
            source=source,
        )

    @app.put("/v1/personal-practice/{question_id}/favorite", status_code=204)
    def practice_favorite(question_id: str, value: bool, token: token_type):
        call(token, PersonalPractice, "favorite", question_id, value, write=True)
        return Response(status_code=204)

    @app.post("/v1/personal-practice/{question_id}/answers", response_model=PracticeReceipt)
    def answer_personal_question(question_id: str, data: PracticeResponse, token: token_type):
        return call(token, PersonalPractice, "answer", question_id, data, write=True)

    @app.get("/v1/personal-practice/receipts/{command_id}", response_model=PracticeReceipt)
    def practice_receipt(command_id: UUID, token: token_type):
        return call(token, PersonalPractice, "receipt", command_id)

    @app.get("/v1/personal-practice/anki.tsv", response_class=Response)
    def practice_anki(token: token_type):
        with database.transaction(snapshot=True) as conn:
            actor = Identity(PgIdentityStore(conn)).authenticate(token)
            body = render_anki_export(list(PersonalPractice(conn).cards(actor)))
        return file(body, "text/tab-separated-values", "personal-practice.tsv")

    @app.post("/v1/material-reader/resolve", response_model=DocumentBlock)
    def resolve_selection(data: MaterialRef, token: token_type):
        return call(token, ReaderMarks, "resolve", data)

    @app.put("/v1/material-reader/marks", response_model=ReaderMark)
    def mark_passage(data: ReaderMark, token: token_type):
        return call(token, ReaderMarks, "save", data, write=True)

    @app.get("/v1/material-reader/marks", response_model=list[ReaderMark])
    def reader_marks(document_id: UUID, revision: int, token: token_type):
        return call(token, ReaderMarks, "list", document_id, revision)

    @app.get("/v1/material-reader/outline", response_model=list[Chapter])
    def reader_outline(document_id: UUID, revision: int, token: token_type):
        return sorted(
            call(token, ReaderMarks, "outline", document_id, revision), key=lambda r: r["ordinal"]
        )

    @app.get(
        "/v1/material-reader/{document_id}/{revision}/pages/{page}.png", response_class=Response
    )
    def reader_page(document_id: UUID, revision: int, page: int, token: token_type):
        import base64

        from leornian.modules.knowledge.file_parser import extract_file
        from leornian.modules.knowledge.materials import Materials

        def version():
            with database.transaction() as conn:
                actor = Identity(PgIdentityStore(conn)).authenticate(token)
                m = Materials(conn)
                m.require_use(actor, document_id, revision, "teaching")
                return m.version(actor, document_id, revision)

        doc = version()
        part = next((p for p in doc.pages if p.number == page), None)
        if not part or not doc.upload_id:
            raise BusinessError("not_found", "当前教材没有这一页原图。")
        if doc.format == "pdf":
            mode = f"pdf-page:{page}"
        elif doc.format in {"epub", "pptx", "docx"} and part.region:
            mode = f"{doc.format}-image:{page}"
        elif doc.format in {"jpeg", "png"} and part.region:
            mode = "image-region:" + ":".join(map(str, [page, *part.region]))
        else:
            raise BusinessError("not_found", "当前教材段落没有图像区域。")
        raw = material_files.original(token, doc.upload_id, "teaching")
        image = extract_file(raw, mode)["image"]
        version()
        return Response(
            base64.b64decode(image), media_type="image/png", headers={"Cache-Control": "no-store"}
        )

    @app.get("/v1/teaching-style/options", response_model=dict[str, list[str]])
    def teaching_options(token: token_type):
        with database.transaction(snapshot=True) as conn:
            Identity(PgIdentityStore(conn)).authenticate(token)
        return OPTIONS

    def style_scope(connection, actor, subject, plan_id):
        if subject and plan_id:
            raise BusinessError("invalid_request", "请选择一个学科或一门课程。")
        if plan_id:
            from leornian.bootstrap.handbook import confirmed_course

            confirmed_course(connection, actor, plan_id)
            return f"course:{plan_id}"
        return f"subject:{subject}" if subject else "global"

    @app.get("/v1/teaching-style", response_model=list[StyleEdit])
    def teaching_style(
        token: token_type, history: bool = False,
        subject: TeachingFramework | None = None, plan_id: UUID | None = None,
    ):
        with database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            scope = style_scope(connection, actor, subject, plan_id)
            service = TeachingStyle(connection)
            read = service.history if history else service.current
            return read(actor, scope=scope)

    @app.get("/v1/teaching-style/debug-trace", response_model=list[DebugTrace])
    def debug_trace(token: token_type):
        return call(token, TeachingStyle, "debug_trace")

    @app.get("/v1/teaching-style/debug-defaults", response_model=list[DebugDefault])
    def debug_defaults(token: token_type):
        return call(token, TeachingStyle, "defaults")

    @app.put("/v1/teaching-feedback", response_model=Feedback)
    def feedback(data: Feedback, token: token_type):
        with database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection, serialize_actor=True)).authenticate(token)
            focus = changed_feedback_focus(connection, actor, data.turn_id, data.value)
            result = TeachingStyle(connection).feedback(actor, data.turn_id, data.value)
            if focus:
                from leornian.bootstrap.handbook import observe_in

                observe_in(
                    connection, actor, Identity.digest(token), plan_id=focus.plan_id,
                    revision=focus.expected_plan_revision, node_key=focus.node_key,
                    kind="feedback", ref=data.turn_id,
                )
            return result

    @app.get("/v1/teaching-feedback", response_model=list[FeedbackRow])
    def feedback_history(token: token_type):
        return call(token, TeachingStyle, "feedback_history")

    @app.put("/v1/teaching-style/{dimension}", response_model=StyleEdit)
    def change_teaching_style(
        dimension: StyleDimension, data: StyleInput, token: token_type,
        subject: TeachingFramework | None = None, plan_id: UUID | None = None,
    ):
        with database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection, serialize_actor=True)).authenticate(token)
            scope = style_scope(connection, actor, subject, plan_id)
            return TeachingStyle(connection).edit(actor, dimension, data, scope=scope)

    @app.get("/v1/study-notes", response_model=list[StudyNote])
    def study_notes(token: token_type):
        return call(token, PersonalNotes, "list")

    @app.put("/v1/study-notes/{note_id}", response_model=StudyNote)
    def save_study_note(note_id: UUID, data: NoteDraft, token: token_type):
        return call(token, PersonalNotes, "save", note_id, data, write=True)

    @app.get("/v1/study-notes/{note_id}/report.docx", response_class=Response)
    def export_report(note_id: UUID, token: token_type):
        row = call(token, PersonalNotes, "get", note_id)
        return file(
            markdown_to_docx("# " + row["title"] + "\n\n" + row["body"]),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "study-report.docx",
        )

    @app.get("/v1/study-notes/{note_id}/report.md", response_class=Response)
    def export_note(note_id: UUID, token: token_type):
        row = call(token, PersonalNotes, "get", note_id)
        return file("# " + row["title"] + "\n\n" + row["body"], "text/markdown", "study-note.md")

    @app.get("/v1/study-notes/{note_id}/proposals", response_model=list[ProposalView])
    def proposals(note_id: UUID, token: token_type):
        return call(token, PersonalNotes, "proposals", note_id)

    @app.post("/v1/study-notes/{note_id}/proposals", response_model=ProposalView)
    def propose(note_id: UUID, data: NoteProposal, token: token_type):
        from leornian.modules.tutor.infrastructure import PgTutorStore

        with database.transaction() as db:
            actor = Identity(PgIdentityStore(db, serialize_actor=True)).authenticate(token)
            if data.source_turn_id:
                rows = PgTutorStore(db).published_note_sources(actor, data.source_turn_id)
                if not rows or not data.after_text or data.after_text not in rows[0]["reply"]:
                    raise BusinessError("precondition_failed", "建议文字必须来自自己的已发布讲解。")
            return PersonalNotes(db).propose(actor, note_id, data)

    @app.get("/v1/study-note-sources", response_model=list[PublishedNoteSource])
    def sources(token: token_type):
        from leornian.modules.tutor.infrastructure import PgTutorStore

        return call(token, PgTutorStore, "published_note_sources")

    @app.put("/v1/study-notes/{note_id}/proposals/{proposal_id}", response_model=StudyNote)
    def decide(note_id: UUID, proposal_id: UUID, accept: bool, token: token_type):
        return call(token, PersonalNotes, "decide", note_id, proposal_id, accept, write=True)

    @app.get("/v1/study-notes/{note_id}/suggestions", response_model=list[NoteSuggestion])
    def list_suggestions(note_id: UUID, token: token_type):
        return suggestions.get(token, note_id)

    @app.get("/v1/study-notes/{note_id}/suggestions/{request_id}", response_model=NoteSuggestion)
    def suggestion_receipt(note_id: UUID, request_id: UUID, token: token_type):
        return suggestions.get(token, note_id, request_id)

    @app.post(
        "/v1/study-notes/{note_id}/suggestions", response_model=NoteSuggestion, status_code=202,
    )
    def suggest(note_id: UUID, data: NoteSuggestionInput, token: token_type):
        return suggestions.submit(token, note_id, data)

    @app.get("/v1/conversations/{conversation_id}/solve-steps", response_model=list[SolveStep])
    def steps(conversation_id: UUID, token: token_type):
        return call(token, SolveSteps, "list", conversation_id)

    @app.get("/v1/conversations/{conversation_id}/my-tasks", response_model=list[CourseTask])
    def tasks(conversation_id: UUID, token: token_type):
        return call(token, SolveSteps, "tasks", conversation_id)

    @app.put("/v1/conversations/{conversation_id}/my-tasks", response_model=CourseTask)
    def task(conversation_id: UUID, data: TaskChange, token: token_type):
        return call(token, SolveSteps, "task", conversation_id, data, write=True)

    @app.post("/v1/conversations/{conversation_id}/solve-steps", response_model=SolveStep)
    def step(conversation_id: UUID, data: SolveStep, token: token_type):
        return call(token, SolveSteps, "save", conversation_id, data, write=True)

    @app.get("/v1/course-progress", response_model=list[CourseProgress])
    def course_progress(token: token_type):
        return LearningEvidenceWorkflow(database).courses(token)

    @app.post("/v1/course-transcripts/import", response_model=ImportedNotes)
    def import_transcript(data: CourseTranscript, token: token_type):
        return call(token, TranscriptImport, "save", data, write=True)

    @app.get("/v1/model-usage", response_model=AccountUsage)
    def account_usage(token: token_type, year: int = Query(ge=1970, le=9998),
                      zone: str = Query("UTC", max_length=100)):
        try:
            tz = ZoneInfo(zone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise BusinessError("invalid_request", "请选择有效时区。") from exc
        return call(token, UsageReport, "year", year, tz)

    @app.get("/v1/conversations/{conversation_id}/usage", response_model=list[CallSummary])
    def usage(conversation_id: UUID, token: token_type):
        return call(token, CourseUsage, "list", conversation_id)

    @app.get(
        "/v1/conversations/{conversation_id}/usage/calls", response_model=list[CourseCallUsage],
    )
    def usage_calls(conversation_id: UUID, token: token_type, before: UUID | None = None):
        return call(token, CourseUsage, "calls", conversation_id, before)

    @app.get("/v1/call-receipts/{call_id}", response_model=CallSummary)
    def receipt(call_id: UUID, token: token_type):
        return call(token, CourseUsage, "get", call_id)

    @app.get("/v1/call-receipts/{call_id}/provider-status", response_model=ProviderObservation)
    def provider_status(call_id: UUID, token: token_type):
        from leornian.bootstrap.provider_lookup import provider_lookup

        return provider_lookup(database, token, call_id)

    @app.get("/v1/conversations/{conversation_id}/transcript.md", response_class=Response)
    def transcript(conversation_id: UUID, token: token_type):
        from leornian.modules.tutor.application import Tutor
        from leornian.modules.tutor.infrastructure import PgTutorStore

        with database.transaction() as db:
            actor = Identity(PgIdentityStore(db)).authenticate(token)
            store = PgTutorStore(db)
            tutor = Tutor(store)
            tutor.get(actor, conversation_id)
            lines = ["# 学习会话"]
            for t in store.exportable_turns(actor, conversation_id):
                if t.selected_passage:
                    from leornian.modules.knowledge.reader_marks import ReaderMarks

                    ReaderMarks(db).resolve(actor, t.selected_passage)
                lines.extend(
                    [
                        "",
                        f"## {t.created_at:%Y-%m-%d %H:%M %Z} · "
                        f"{t.context_focus.node_key or '课程'}",
                        *([f"追问分支：{t.teaching_branch_id}"] if t.teaching_branch_id else []),
                        *([] if t.teaching_intent_id else ["", "学员：", t.user_text]),
                        "",
                        "导师：",
                        t.assistant_text or "",
                    ]
                )
        return file("\n".join(lines), "text/markdown", "conversation.md")

    @app.get("/v1/plans/{plan_id}/handout/{revision}.md", response_class=Response)
    def handout(plan_id: UUID, revision: int, token: token_type):
        from leornian.bootstrap.material_consumers import read_citations_in
        from leornian.modules.knowledge.application import Knowledge
        from leornian.modules.learning.lessons import Lessons
        from leornian.modules.learning.planning import Plans

        with database.transaction() as db:
            actor = Identity(PgIdentityStore(db)).authenticate(token)
            plans = Plans(db)
            plan = plans.get(actor, plan_id)
            candidates = plans.history(actor, plan_id, before=revision + 1, limit=1)
            if not candidates or candidates[0].revision != revision:
                raise BusinessError("not_found", "找不到这版路线。")
            route = candidates[0]
            lines = ["# " + route.document.title, f"路线版本 {revision}"]
            count = 0
            for node in route.document.nodes:
                lesson = Lessons(db).for_node(actor, plan_id, revision, node.key)
                if not lesson:
                    continue
                count += 1
                lines.extend(["", "## " + lesson.document.title, lesson.document.introduction])
                for section in lesson.document.sections:
                    original = Knowledge(db).current(actor, plan.goal_id, section.source_refs)
                    read_citations_in(db, actor, plan.goal_id, section.material_citations)
                    lines.extend(["", "### " + section.heading, section.explanation])
                    if section.code_example:
                        fence = "`" * (
                            max(
                                [
                                    2,
                                    *[len(x) for x in re.findall(r"`+", section.code_example)],
                                ]
                            )
                            + 1
                        )
                        lines.append(f"{fence}\n{section.code_example}\n{fence}")
                    lines.extend(
                        f"来源：{s.title} · v{s.revision} · {s.source_url}" for s in original
                    )
                    for citation in section.material_citations:
                        ref = citation.ref
                        lines.append(
                            f"来源：{ref.document_id} · v{ref.document_revision} · "
                            f"{ref.span.start}–{ref.span.end}"
                        )
                lines.extend(
                    ["", "回想一下：", *("- " + s for s in lesson.document.recall_prompts)]
                )
            if not count:
                raise BusinessError("not_found", "这版路线还没有已发布的课时。")
        return file("\n\n".join(lines), "text/markdown", "course-handout.md")

    @app.get("/v1/study-calendar.ics", response_class=Response)
    def study_calendar(token: token_type):
        return file(call(token, PersonalNotes, "calendar"), "text/calendar", "leornian-reviews.ics")

    @app.get("/v1/study-schedule", response_model=list[StudySchedule])
    def schedule(token: token_type):
        return call(token, PersonalNotes, "schedule")

    @app.post("/v1/study-schedule", response_model=StudySchedule)
    def add_schedule(data: StudySchedule, token: token_type):
        return call(token, PersonalNotes, "schedule_entry", data, write=True)

    @app.delete("/v1/study-schedule/{entry_id}", status_code=204)
    def remove_schedule(entry_id: UUID, token: token_type):
        call(token, PersonalNotes, "remove_schedule", entry_id, write=True)
        return Response(status_code=204)

    @app.get("/v1/study-journal", response_model=list[JournalDay])
    def journal(token: token_type, zone: str = "UTC"):
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise BusinessError("invalid_request", "未知时区。") from exc
        return sorted(
            [
                *call(token, PersonalPractice, "daily", zone),
                *call(token, PersonalNotes, "daily", zone),
            ],
            key=lambda r: (r["day"], r["kind"]),
            reverse=True,
        )
