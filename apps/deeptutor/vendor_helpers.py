"""Refresh the explicitly used Apache-2.0 helpers from the pinned DT checkout."""

import ast
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / ".local/upstream/DeepTutor-product"
PIN = "122cd9846e692fe8e5637815a626e906d4f7dc9c"
DEST = ROOT / "backend/src/leornian/vendor/deeptutor"


def original(path):
    return subprocess.check_output(["git", "-C", UPSTREAM, "show", f"{PIN}:{path}"])


def selected(source, names):
    nodes = ast.parse(source).body
    definitions = {}
    for node in nodes:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            definitions[node.name] = node
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                definitions[alias.asname or alias.name.split(".")[0]] = node
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(target, ast.Name):
                    definitions[target.id] = node
    kept = set()

    def keep(name):
        node = definitions[name]
        if node not in kept:
            kept.add(node)
            for ref in ast.walk(node):
                if isinstance(ref, ast.Name) and ref.id in definitions:
                    keep(ref.id)

    for name in [*names, "annotations"]:
        keep(name)
    lines = source.splitlines()
    return (
        "\n\n".join(
            "\n".join(
                lines[
                    min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
                    - 1 : node.end_lineno
                ]
            )
            for node in nodes
            if node in kept
        )
        + "\n"
    )


def main():
    if (
        subprocess.check_output(["git", "-C", UPSTREAM, "rev-parse", "HEAD"], text=True).strip()
        != PIN
    ):
        raise SystemExit("Use the pinned checkout from pnpm deeptutor:prepare")
    DEST.mkdir(parents=True, exist_ok=True)
    for out, (path, names) in {
        "epub": (
            "utils/document_extractor",
            ["_epub_content_files", "_epub_package_navigation", "_validate_epub_archive"],
        ),
        "slides": ("utils/document_images", ["ordered_pptx_slide_members"]),
        "practice_import": ("services/practice/importing", None),
        "practice_answers": ("services/practice/answers", None),
        "anki": ("notes/anki_export", ["render_anki_export"]),
        "word": ("co_writer/docx_converter", ["markdown_to_docx"]),
        "bibtex": ("utils/bibtex_converter", None),
        "parser_signature": ("services/parsing/signature", None),
        "usage_frame": ("services/llm/usage_frame", None),
        "embedding_validation": ("services/embedding/validation", None),
        "metrics": ("services/rag/eval/metrics", None),
        "dataset": ("services/rag/eval/dataset", None),
        "kiwix": ("services/rag/pipelines/kiwix/client", None),
        "ima_envelope": ("services/rag/pipelines/ima/envelope", None),
        "calendar_text": ("services/calendar/ics", ["_text", "_fold"]),
    }.items():
        path = f"deeptutor/{path}.py"
        source = original(path).decode()
        text = selected(source, names) if names else source
        if out == "anki":
            text = text.replace("DeepTutor", "Leornian").replace('"deeptutor', '"leornian')
        (DEST / f"{out}.py").write_text(
            f"# Adapted from HKUDS/DeepTutor {PIN[:8]}, {path}; Apache-2.0.\n" + text,
            encoding="utf-8",
            newline="\n",
        )
    (DEST / "LICENSE").write_bytes(original("LICENSE"))
    (DEST / "THIRD_PARTY_NOTICES.md").write_bytes(original("THIRD_PARTY_NOTICES.md"))
    (ROOT / "backend/evaluations/dt_memory_cases.jsonl").write_bytes(
        original("tests/fixtures/memory_evaluation/cases.jsonl")
    )


if __name__ == "__main__":
    main()
