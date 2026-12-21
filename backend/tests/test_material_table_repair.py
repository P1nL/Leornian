from leornian.modules.knowledge import docling_tables as tables
from leornian.modules.knowledge import file_parser
from leornian.shared_kernel.errors import BusinessError


def page(number):
    return [
        {"kind": "paragraph", "text": text, "source_page": number, "section_path": ["Results"]}
        for text in (
            "Table 2: Results", "Name Value Cost", "A 1.1 2 · 10 <sup>18</sup>",
            "B 3.4 9", "C 5.5 8", "Continue the lesson.",
        )
    ]


def grid(number):
    return {
        "page": number,
        "cells": ["Name", "Value", "Cost", "A", "1.1", "2 · 1018", "B", "3.4", "9",
                  "C", "5.5", "8"],
        "text": "|Name|Value|Cost|\n|---|---|---|\n|A|1.1|2 · 1018|\n|B|3.4|9|\n|C|5.5|8|",
    }


def test_batched_table_recovery_preserves_untouched_pages_and_offsets(monkeypatch):
    existing = page(4)
    existing[1].update(kind="table")
    parsed = file_parser._assemble(
        page(3) + existing + page(5), pages=[{"number": n} for n in (3, 4, 5)],
        parser_version="auto.pdf.v1",
    )
    modes = []

    def parse(content, mode, **kwargs):
        modes.append(mode)
        if mode.startswith("engine:auto:"):
            assert not kwargs
            return parsed
        assert kwargs["budget"] == 1792
        return {"tables": [grid(3), grid(5)], "version": "2.156.0"}

    monkeypatch.setattr(file_parser, "_isolated", parse)
    monkeypatch.setattr(tables, "installation", lambda: ("ready", "weights", 1792))
    result = file_parser.extract_file(b"fixture", "engine:auto:pdf:3:5::1:1")
    assert modes == ["engine:auto:pdf:3:5::1:1", "engine:tables:pdf:3,5"]
    assert result["text"].count("Table 2: Results") == 3
    assert result["text"].count("2 · 10^18") == 2
    assert result["pages"] == parsed["pages"]
    assert "docling-2.156.0" in result["parser_version"]
    assert [b["source_page"] for b in result["blocks"] if b["kind"] == "table"] == [3, 4, 5]
    assert all(result["text"][b["start"]:b["end"]] == b["text"] for b in result["blocks"])
    assert all(b["section_path"] == ["Results"] for b in result["blocks"])
    assert parsed["text"].count("<sup>18</sup>") == 3


def test_optional_table_recognition_retains_baseline_on_mismatch_or_limit(monkeypatch):
    parsed = file_parser._assemble(page(3), parser_version="auto.pdf.v1")
    mismatch = grid(3)
    mismatch["cells"][4] = "11"
    assert tables.apply_tables(parsed, {"tables": [mismatch]}) is parsed
    assert tables._normalized("a_b * x**2") == "a_b*x**2"
    assert tables._restore_powers(
        "A 2 · 10 <sup>19</sup> B 1019", "|A|2 · 1019|B|1019|",
    ) == "|A| 2 · 10^19 |B|1019|"
    assert tables._restore_powers(
        "A 2 · 10 <sup>19</sup> B 2 · 1019", "|A|2 · 1019|B|2 · 1019|",
    ) is None
    occupied = page(4) + [{**page(4)[0], "kind": "table"}]
    assert list(tables.missing_tables(occupied)) == []
    monkeypatch.setattr(tables, "installation", lambda: ("ready", "weights", 1792))

    def limited(*args, **kwargs):
        raise BusinessError("material_parser_timeout", "timeout")

    assert tables.enrich(b"fixture", parsed, limited) is parsed
    monkeypatch.setattr(tables, "installation", lambda: ("insufficient_memory", None, 0))
    assert tables.enrich(b"fixture", parsed, None) is parsed
    monkeypatch.setattr(file_parser, "_isolated", lambda *args, **kwargs: parsed)
    monkeypatch.setattr(tables, "enrich", None)
    for mode in ("engine:auto:pdf:3:3::0:1", "engine:auto:pdf:3:3::1:0", "engine:docling:pdf:3:3"):
        assert file_parser.extract_file(b"fixture", mode) is parsed


def test_docling_deployment_reports_missing_weights_without_loading_models(tmp_path, monkeypatch):
    monkeypatch.delenv("LEORNIAN_DOCLING_ARTIFACTS", raising=False)
    assert tables.installation()[0] == "disabled"
    monkeypatch.setenv("LEORNIAN_DOCLING_ARTIFACTS", str(tmp_path))
    assert tables.installation()[0] == "missing_weights"
