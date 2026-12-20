"""A portable transcript imports as the learner's notes, never as assessment evidence."""

from datetime import datetime
from typing import Literal
from uuid import UUID, uuid5

from pydantic import Field

from leornian.modules.learning.personal_notes import NoteDraft, PersonalNotes
from leornian.modules.tutor.contracts import TeachingFocus
from leornian.shared_kernel.contracts import Contract


class TranscriptTurn(Contract):
    id: UUID
    user_text: str | None
    assistant_text: str | None
    purpose: Literal["teaching", "planning"]
    context_focus: TeachingFocus | None = None
    branch_id: UUID | None = None
    stage_texts: list[str] = Field(default_factory=list)
    created_at: datetime
    completed_at: datetime | None


class CourseTranscript(Contract):
    format: Literal["leornian.course-transcript.v1"]
    conversation_id: UUID
    goal_id: UUID
    title: str = Field(min_length=1, max_length=300)
    turns: list[TranscriptTurn]


class ImportedNotes(Contract):
    note_ids: list[UUID]


class TranscriptImport:
    def __init__(self, connection):
        self.notes = PersonalNotes(connection)

    def save(self, actor, transcript):
        sections = [f"课程：{transcript.title}\n原会话：{transcript.conversation_id}\n"]
        for turn in transcript.turns:
            focus = turn.context_focus
            node = (
                f" · 路线 {focus.plan_id} / v{focus.expected_plan_revision} / {focus.node_key}"
                if focus and focus.plan_id
                else ""
            )
            branch = f" · 追问 {turn.branch_id}" if turn.branch_id else ""
            sections.append(f"\n## {turn.created_at.isoformat()}{node}{branch}\n")
            if turn.user_text:
                sections.append(f"\n学员：{turn.user_text}\n")
            for reply in [*turn.stage_texts, turn.assistant_text]:
                if reply:
                    sections.append(f"\n导师：{reply}\n")
        text = "".join(sections)
        ids = []
        for pos in range(0, len(text), 100_000):
            part = pos // 100_000 + 1
            body = text[pos : pos + 100_000]
            note_id = uuid5(
                actor.id, f"course-transcript:{transcript.conversation_id}:{part}:{body}"
            )
            title = f"{transcript.title[:140]} · 导入对话 {part}"
            self.notes.save(
                actor,
                note_id,
                NoteDraft(
                    title=title,
                    body=body,
                    expected_revision=0,
                ),
            )
            ids.append(note_id)
        return ImportedNotes(note_ids=ids)
