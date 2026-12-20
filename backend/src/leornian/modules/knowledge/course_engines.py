"""Learner defaults. The upload or search retains the engine it started with."""

from importlib.util import find_spec
from typing import Literal

from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError

Parser = Literal["builtin", "pymupdf4llm", "liteparse", "markitdown", "docling"]
Retriever = Literal["native", "llamaindex", "pageindex", "graphrag", "lightrag"]

PARSERS = {
    "builtin": ("Leornian", (), None),
    "pymupdf4llm": ("PyMuPDF4LLM", ("pdf",), "pymupdf4llm"),
    "liteparse": ("LiteParse", ("pdf",), "liteparse"),
    "markitdown": ("MarkItDown", ("docx",), "markitdown"),
    "docling": ("Docling", ("pdf", "docx", "pptx"), "docling"),
}
RETRIEVERS = {
    "native": ("Leornian", (), None),
    "llamaindex": ("LlamaIndex", (), "llama_index"),
    "pageindex": ("PageIndex OSS", (), "pageindex"),
    "graphrag": ("GraphRAG", (), "graphrag"),
    "lightrag": ("LightRAG", (), "lightrag"),
}


class CourseEngineChoices(Contract):
    parser: Parser = "builtin"
    retriever: Retriever = "native"


class CourseEngineOption(Contract):
    id: str
    label: str
    formats: tuple[str, ...]
    available: bool


class CourseEngineSettings(CourseEngineChoices):
    parsers: list[CourseEngineOption]
    retrievers: list[CourseEngineOption]


def enabled(module):
    return module is None or find_spec(module) is not None


def options(entries):
    return [
        CourseEngineOption(id=key, label=label, formats=formats, available=enabled(module))
        for key, (label, formats, module) in entries.items()
    ]


class CourseEngines:
    def __init__(self, db):
        self.db = db

    def get(self, actor):
        row = self.db.execute(
            "SELECT parser,retriever FROM knowledge.course_material_engines WHERE actor_id=%s",
            (actor.id,),
        ).fetchone()
        return CourseEngineChoices(**(row or {}))

    def view(self, actor):
        return CourseEngineSettings(
            **self.get(actor).model_dump(), parsers=options(PARSERS),
            retrievers=options(RETRIEVERS),
        )

    def save(self, actor, selection):
        for name, entries in ((selection.parser, PARSERS), (selection.retriever, RETRIEVERS)):
            if not enabled(entries[name][2]):
                raise BusinessError("precondition_failed", f"{entries[name][0]} 尚未安装。")
        self.db.execute(
            "INSERT INTO knowledge.course_material_engines(actor_id,parser,retriever)"
            " VALUES (%s,%s,%s) ON CONFLICT(actor_id) DO UPDATE SET"
            " parser=EXCLUDED.parser,retriever=EXCLUDED.retriever,"
            " policy=course_material_engines.policy-'parser',"
            " revision=course_material_engines.revision+1",
            (actor.id, selection.parser, selection.retriever),
        )
        return self.view(actor)

    def parser_for(self, actor, format):
        choice = self.get(actor).parser
        return choice if format in PARSERS[choice][1] else "builtin"
