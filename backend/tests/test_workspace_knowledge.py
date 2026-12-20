import asyncio
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_course_material_engines import layout_pdf
from test_material_files import pdf_bytes
from test_web_browser import workspace_home as workspace_home

from leornian.entrypoints.workspace_knowledge import (
    install_workspace_knowledge,
    selected_knowledge,
    verify_selected_knowledge,
)
from leornian.shared_kernel.errors import BusinessError


def test_missing_embedding_does_not_activate_setup_on_first_chat(workspace_home):
    from deeptutor.capabilities.setup import binding
    from deeptutor.capabilities.setup.capability import SetupCapability

    install_workspace_knowledge()
    state = {}
    context = SimpleNamespace(
        active_capability="chat", user_message="请演示一条二次函数曲线。",
        conversation_history=[], extension=lambda name: state.setdefault(name, {}),
    )
    setup = SetupCapability()
    assert not setup.is_active(context)
    assert setup.system_block(context, language="zh", prompts={}) is None
    state.clear()
    context.user_message = "帮我配置嵌入模型"
    assert setup.is_active(context)
    gap, = [gap for gap in binding.cached_gaps(context) if gap.key == "catalog.embedding"]
    assert not gap.blocking and "local text lookup" in gap.remedy


def test_local_research_limits_equal_score_hits_and_reuses_only_selected_pages(monkeypatch):
    from leornian.modules.knowledge import local_research

    research = local_research.LocalResearch()
    seen = []

    def cached_pages(digest, requested):
        seen.append(requested)
        return {n: [f"optics paragraph on page {n}"] for n in requested}

    def extract(data, mode):
        assert mode == "pdf-outline"
        return {"page_count": 1000, "outline": [
            {"page": 12, "title": "optics", "depth": 1},
            {"page": 42, "title": "acoustics", "depth": 1},
        ]}

    monkeypatch.setattr(local_research, "extract_file", extract)
    inputs = {"read": lambda key, limit: key.encode(), "cached_pages": cached_pages, "limit": 3}
    hits, partial = research.search("optics", ["book.pdf"], **inputs)
    assert partial and [hit.page for hit in hits] == [12, 13, 14]
    research.search("optics", ["book.pdf"], **inputs)
    assert seen == [set(range(12, 32))]
    hits, partial = research.search("optics", [f"optics-{i}.md" for i in range(60)], **inputs)
    assert [hit.key for hit in hits] == ["optics-0.md", "optics-1.md", "optics-2.md"]
    assert not partial
    research.search("optics", ["book.pdf"], **inputs)
    assert len(seen) == 2


def test_attached_raw_documents_use_local_evidence_with_frozen_scope(workspace_home, monkeypatch):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.multi_user.knowledge_access import current_kb_manager
    from deeptutor.runtime.registry.tool_registry import ToolRegistry
    from deeptutor.runtime.stream_bus import StreamBus
    from deeptutor.services.rag.service import RAGService
    from deeptutor.tools.builtin import RAGTool

    from leornian.entrypoints import workspace_knowledge
    from leornian.modules.knowledge import local_research

    manager = current_kb_manager()
    assert manager.base_dir.resolve().is_relative_to(workspace_home.resolve())
    name = "Explicitly selected book"
    folder = manager.base_dir / name / "raw"
    folder.mkdir(parents=True)
    manager.register_knowledge_base(name)
    (folder / "a.md").write_text("# 光学\n\n叶绿素浓度与遥感反射率 Rrs", encoding="utf-8")
    (folder / "b.md").write_text("叶绿素 outside_scope", encoding="utf-8")
    (folder / "book.pdf").write_bytes(layout_pdf())
    native_calls = []

    async def native(*args, **kwargs):
        native_calls.append(kwargs["kb_name"])
        return {"content": "native", "sources": [{"source": "a.md", "content": "native"}]}

    monkeypatch.setattr(RAGService, "search", native)
    install_workspace_knowledge()
    tool = RAGTool()
    parsed = []
    real_extract = local_research.extract_file

    def extract(content, mode):
        parsed.append(mode)
        return real_extract(content, mode)

    monkeypatch.setattr(local_research, "extract_file", extract)

    pipeline = AgenticChatPipeline.__new__(AgenticChatPipeline)
    pipeline.registry = ToolRegistry()
    pipeline.registry.register(tool)
    pipeline._is_partner_turn = lambda _: False
    pipeline._active_loop_capabilities = lambda _: []
    pipeline.event_source, pipeline.event_stage = "chat", "responding"
    pipeline._t = lambda key, default="": default
    context = SimpleNamespace(active_capability="chat", knowledge_bases=[name])

    async def run():
        with selected_knowledge(pipeline, context):
            selected = await tool.execute(
                kb_name=name, query="叶绿素 Rrs", source_path="a.md",
            )
            assert selected.success, selected.content
            assert "遥感反射率" in selected.content and "outside_scope" not in selected.content
            assert selected.sources[0]["document_key"] == "a.md"
            seed = await pipeline._seed_search_one_kb(name, "Dictionaries retain", StreamBus())
            assert seed and "Dictionaries retain" in seed[0]
            assert seed[1][0]["page"] in {1, 2, 3, 4}
            previous = list(parsed)
            again = await tool.execute(
                kb_name=name, query="Dictionaries retain", source_path="book.pdf",
            )
            assert again.success and again.sources[0]["source_ref"]["document_key"] == "book.pdf"
            assert parsed == previous and not native_calls
            (folder / "long.pdf").write_bytes(pdf_bytes(["Readable text about optics"] * 40))
            large = await tool.execute(kb_name=name, query="optics", source_path="long.pdf")
            assert large.success and large.metadata["partial"]
            assert parsed[len(previous):] == ["pdf-outline", "engine:auto:pdf:1:4::1:1"]
            assert all(source["page"] in {1, 2, 3, 4} for source in large.sources)
            await asyncio.to_thread(verify_selected_knowledge)
            (folder / "a.md").write_text("new revision", encoding="utf-8")
            with pytest.raises(BusinessError):
                await asyncio.to_thread(verify_selected_knowledge)
        verify_selected_knowledge()
        with selected_knowledge(pipeline, SimpleNamespace(active_capability="mastery")):
            assert (await tool.execute(kb_name=name, query="Rrs")).content == "native"
        assert native_calls == [name]
        monkeypatch.setattr(workspace_knowledge, "_channel", lambda _: ("llamaindex", "configured"))
        with selected_knowledge(pipeline, context):
            seed = await pipeline._seed_search_one_kb(name, "Rrs", StreamBus())
            assert seed[0] == "native"
            assert (await tool.execute(kb_name=name, query="Rrs")).content == "native"
            assert native_calls == [name, name]
            await tool.execute(kb_name=name, query="Rrs", source_path="a.md")
            assert native_calls == [name, name, name]
            (folder / "a.md").unlink()
            with pytest.raises(BusinessError):
                await tool.execute(kb_name=name, query="Rrs")

    asyncio.run(run())


@pytest.mark.skipif(
    not os.environ.get("LEORNIAN_RETRIEVAL_CORPUS"),
    reason="requires the public PDF and Chinese Python tutorial evaluation samples",
)
def test_selected_workspace_retrieval_corpus(workspace_home, monkeypatch):
    """Compare whole-library and single-document retrieval against the same exact passages."""
    from deeptutor.multi_user.knowledge_access import current_kb_manager
    from deeptutor.services.rag.service import RAGService
    from deeptutor.tools.builtin import RAGTool

    root = Path(__file__).resolve().parents[2]
    samples = Path(os.environ["LEORNIAN_RETRIEVAL_CORPUS"])
    files = {
        "controlflow.html": samples / "v31-python-controlflow.html",
        "attention.pdf": samples / "v31-math-attention.pdf",
        "tutorial.pdf": (
            root / ".runtime/material-live-20261112/python-tutorial-dependency-update.pdf"
        ),
        "skill.md": root / "docs/architecture/skill-system.md",
    }
    cases = [
        ("文档字符串", "controlflow.html", "文档字符串", None),
        ("任意实参列表", "controlflow.html", "任意实参列表", None),
        ("仅限关键字参数", "controlflow.html", "仅限关键字参数", None),
        ("enumerate 函数", "controlflow.html", "enumerate()", None),
        ("break 和 continue", "controlflow.html", "continue", None),
        ("pos_only_arg", "controlflow.html", "pos_only_arg", None),
        ("kwd_only_arg", "controlflow.html", "kwd_only_arg", None),
        ("combined_example", "controlflow.html", "combined_example", None),
        ("teaching_skill", "skill.md", "teaching_skill", None),
        ("教学 Skill 宿主调度", "skill.md", "宿主调度", None),
        ("程序执行推演", "skill.md", "程序执行推演", None),
        ("Numbers interpreter", "tutorial.pdf", "interpreter", 1),
        ("first comment", "tutorial.pdf", "comment", 1),
        ("Python calculator", "tutorial.pdf", "calculator", 1),
        ("softmax QK frac sqrt", "attention.pdf", r"\frac", 4),
        ("Python 如何跳出最近一层循环", "controlflow.html", "break 语句将跳出", None),
        ("怎样继续执行循环的下一次迭代", "controlflow.html", "continue 语句将继续", None),
        ("函数定义中如何仅限使用位置形参", "controlflow.html", "pos_only_arg", None),
        ("只允许关键字参数的函数定义", "controlflow.html", "kwd_only_arg", None),
    ]
    negatives = [
        "阿尔茨海默病", "rustc_codegen_cranelift", "陶瓷烧结温度",
        "Python 教材里的 `phantom_transform_step` 函数",
    ]
    name = "Public evaluation"
    manager = current_kb_manager()
    assert manager.base_dir.resolve().is_relative_to(workspace_home.resolve())
    folder = manager.base_dir / name / "raw"
    folder.mkdir(parents=True)
    for key, path in files.items():
        (folder / key).write_bytes(path.read_bytes())
    manager.register_knowledge_base(name)

    async def disallow(*args, **kwargs):
        pytest.fail("No remote model or native embedding is needed for this corpus")

    monkeypatch.setattr(RAGService, "search", disallow)
    install_workspace_knowledge()
    pipeline = SimpleNamespace(
        _coexisting_rag_kbs=lambda _: [name], _is_partner_turn=lambda _: False,
    )
    tool = RAGTool()

    async def evaluate(scoped):
        ranks = []
        with selected_knowledge(pipeline, SimpleNamespace(active_capability="chat")):
            for question, file, marker, page in cases:
                restriction = {"source_path": file} if scoped else {}
                result = await tool.execute(kb_name=name, query=question, **restriction)
                if scoped:
                    assert all(hit["document_key"] == file for hit in result.sources)
                rank = next((
                    i for i, hit in enumerate(result.sources[:5], 1)
                    if hit["document_key"] == file and (not page or hit.get("page") == page)
                    and marker.casefold() in hit["content"].casefold()
                ), None)
                print("scoped" if scoped else "library", question, rank)
                ranks.append(rank)
            for question in negatives:
                restriction = {"source_path": "controlflow.html"} if scoped else {}
                result = await tool.execute(kb_name=name, query=question, **restriction)
                print("negative", question, len(result.sources))
                assert not result.sources
            verify_selected_knowledge()
        print("hits@5", sum(bool(rank) for rank in ranks), "/", len(ranks))
        print("MRR@5", round(sum(1 / rank for rank in ranks if rank) / len(ranks), 4))
        assert all(ranks)

    asyncio.run(evaluate(False))
    asyncio.run(evaluate(True))
