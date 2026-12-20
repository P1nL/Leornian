"""Prepare public teaching texts at fixed upstream revisions. Raw files stay outside Git."""

import argparse
import csv
import json
import re
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen
from xml.etree import ElementTree

REVISIONS = {
    "d2l-ai/d2l-zh": "e6b18ccea71451a55fcd861d7b96fddf2587b09a",
    "rust-lang/book": "c976903459e37407cfa6964530ea3469957b3549",
    "python/cpython": "v3.12.8",
    "progit/progit2-zh": "09db867f3ff66ffc16484d202c7a7546ef69183a",
    "chinese-poetry/chinese-poetry": "b8594f81a89752241442f2ce267d6f66f96704ee",
    "openstax/osbooks-college-physics-bundle": "66fcef29596e3a32818162b837dd0c85b754cbad",
    "GITenberg/Alice-s-Adventures-in-Wonderland_11": "7f18748e114b994d5d9454d5793581bc0b9cf9d7",
    "GITenberg/Pride-and-Prejudice_1342": "81db45c9c48c592f0b77f01fc59e677ad0a5634e",
}


def source(repository, path):
    return f"https://raw.githubusercontent.com/{repository}/{REVISIONS[repository]}/{quote(path)}"


SOURCES = {
    **{
        f"d2l-{name}.md": source("d2l-ai/d2l-zh", f"chapter_preliminaries/{name}.md")
        for name in ("probability", "linear-algebra", "calculus", "autograd")
    },
    **{
        f"rust-{name}.md": source("rust-lang/book", f"src/{name}.md")
        for name in (
            "ch04-01-what-is-ownership", "ch09-02-recoverable-errors-with-result", "ch10-02-traits",
        )
    },
    **{
        f"py-{name}.txt": source("python/cpython", f"Doc/tutorial/{name}.rst")
        for name in ("datastructures", "controlflow", "floatingpoint")
    },
    **{
        f"git-{name}.txt": source("progit/progit2-zh", f"book/02-git-basics/sections/{name}.asc")
        for name in ("recording-changes", "viewing-history", "undoing")
    },
    **{
        f"cn-{name}": source("chinese-poetry/chinese-poetry", f"{book}/{name}.json")
        for book, name in (("论语", "lunyu"), ("诗经", "shijing"), ("楚辞", "chuci"),
                           ("曹操诗集", "caocao"))
    },
    "physics-42033.xml": source(
        "openstax/osbooks-college-physics-bundle", "modules/m42033/index.cnxml",
    ),
    "alice.txt": source("GITenberg/Alice-s-Adventures-in-Wonderland_11", "11-0.txt"),
    "austen.txt": source("GITenberg/Pride-and-Prejudice_1342", "1342-0.txt"),
}


def reading_text(name, original):
    """Use opening readings from longer books and whole chapters for shorter sources."""
    if name.startswith("cn-"):
        sections = []
        for chapter in json.loads(original)[:20]:
            title = chapter.get("title") or chapter["chapter"]
            lines = chapter.get("content") or chapter["paragraphs"]
            sections.append(f"## {title}\n\n" + "\n".join(lines))
        return "\n\n".join(sections)
    if name.endswith(".xml"):
        root = ElementTree.fromstring(original)
        blocks = []
        for element in root.find("{*}content").iter():
            tag = element.tag.split("}")[-1]
            if tag in {"title", "para", "caption"}:
                text = "".join(element.itertext()).strip()
                if text:
                    blocks.append(("## " if tag == "title" else "") + text)
        return "\n\n".join(blocks)
    if name in {"alice.txt", "austen.txt"}:
        return original[:25_000].rsplit("\n\n", 1)[0]
    if name.startswith("git-"):
        return re.sub(r"(?m)^={3,4} ", "## ", original)
    return original


def material(root, name):
    text = (root / name).read_text(encoding="utf-8-sig")
    return reading_text(name, text)


def cases(texts):
    """Each question was paired with a source line before running retrieval."""
    with Path(__file__).with_name("material_queries.tsv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            name = row["source"]
            line = int(row["line"])
            lines = texts[name].splitlines(keepends=True)
            expected = lines[line - 1].rstrip()
            if not expected:
                raise ValueError(f"Empty target at {name}:{line}")
            start = sum(map(len, lines[:line - 1]))
            yield name, line, row["query"], start, start + len(expected)


def locate(texts, case, evidence):
    """Verify every returned quote byte-for-byte at its declared teaching-text offset."""
    name, _, _, start, end = case
    rank = None
    for position, item in enumerate(evidence, 1):
        span = item.ref.span
        if (SOURCES[item.title] != item.source_url
                or texts[item.title][span.start:span.end] != item.text):
            raise ValueError(f"Unverified quotation in {item.title}")
        if rank is None and name == item.title and span.start <= start and end <= span.end:
            rank = position
    return rank


def download(root: Path):
    root.mkdir(exist_ok=True, parents=True)
    for name, url in SOURCES.items():
        path = root / name
        if path.exists():
            continue
        with urlopen(url, timeout=45) as response:
            data = response.read()
        reading_text(name, data.decode("utf-8-sig"))
        path.write_bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    download(parser.parse_args().root)
