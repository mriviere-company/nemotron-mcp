import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from nemotron_mcp import edits, writeback
from nemotron_mcp.config import Settings
from nemotron_mcp.config import load as load_settings

requires_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    base = load_settings()
    return replace(base, write_roots=(tmp_path.resolve(),), overflow_dir=tmp_path / "overflow")


SRC = """import { FEED, SWEEP } from '../config/index.ts';
import { isStrikeCause } from './death.ts';

/** Le fil des morts. */
function drawGround(): void {
  ground.visible = true;
}

export function feedShowAt(t: number): number {
  return t + 40;
}
"""


def block(search: str, replace: str) -> str:
    return f"<<<<<<< SEARCH\n{search}=======\n{replace}>>>>>>> REPLACE\n"


def ok(answer: str, src: str = SRC):
    return edits.apply_edits(src, answer)


def fails(answer: str, src: str = SRC) -> str:
    try:
        edits.apply_edits(src, answer)
    except edits.EditError as e:
        return str(e)
    return ""


def test_simple_replacement():
    text, n, notes = ok(block("export function feedShowAt(t: number): number {\n  return t + 40;\n",
                              "export function feedShowAt(t: number): number {\n  return t;\n"))
    assert n == 1
    assert "return t;\n" in text
    assert "t + 40" not in text
    assert not notes


def test_insertion_neighboring_lines():
    text, _, _ = ok(block("  ground.visible = true;\n}\n", "  ground.visible = true;\n}\n\nfunction drawKillTags(): void {}\n"))
    assert "/** Le fil des morts. */\nfunction drawGround()" in text
    assert "}\n\nfunction drawKillTags" in text


def test_deletion_empty_replacement():
    text, _, _ = ok(block("export function feedShowAt(t: number): number {\n  return t + 40;\n}\n", ""))
    assert "feedShowAt" not in text


def test_blocks_applied_in_order():
    a = block("import { FEED, SWEEP } from '../config/index.ts';\n", "import { SWEEP } from '../config/index.ts';\n")
    b = block("import { SWEEP } from '../config/index.ts';\n", "import { SIM } from '../config/index.ts';\n")
    text, n, _ = ok(a + b)
    assert n == 2
    assert text.startswith("import { SIM }")


def test_ambiguous_anchor_refused():
    src = SRC + "\n/** Le fil des morts. */\n"
    msg = fails(block("/** Le fil des morts. */\n", "/** x */\n"), src)
    assert "found 2 times" in msg


def test_anchor_not_found_closest_line():
    msg = fails(block("9\texport function feedShowAt(t: number): number {\n", "x\n"))
    assert "not found" in msg
    assert "closest line: 9:" in msg


def test_html_entities_decoded_in_ts():
    text, _, notes = ok(block("  return t + 40;\n", "  return t &lt; 0 &amp;&amp; t &gt; -1 ? 0 : t;\n"))
    assert "return t < 0 && t > -1 ? 0 : t;" in text
    assert any("HTML entities" in x for x in notes)


def test_html_entities_kept_in_html_file():
    src = "<p>Tom &amp; Jerry</p>\n<p>fin</p>\n"
    text, _, notes = ok(block("<p>fin</p>\n", "<p>A &amp; B</p>\n"), src)
    assert "<p>A &amp; B</p>" in text
    assert not notes


def test_html_entities_in_anchor_decoded():
    src = "if (a < b && c) go();\n"
    text, _, notes = ok(block("if (a &lt; b &amp;&amp; c) go();\n", "if (a < b) go();\n"), src)
    assert text == "if (a < b) go();\n"
    assert any("HTML entities" in x for x in notes)


def test_tabs_converted_in_space_indented_file():
    text, _, notes = ok(block("  return t + 40;\n", "\treturn t;\n"))
    assert "\n  return t;\n" in text
    assert any("tabs converted" in x for x in notes)


def test_missing_fact_reported():
    msg = fails("MISSING: the name of the snapshot history field in netview.ts\n")
    assert "missing fact" in msg
    assert "snapshot history" in msg


def test_markdown_fenced_blocks_applied():
    ans = "```ts\n" + block("  return t + 40;\n", "  return t;\n") + "```\n"
    text, _, notes = ok(ans)
    assert "return t;\n" in text
    assert not notes


def test_explanation_outside_blocks_noted():
    ans = "Here is the change:\n" + block("  return t + 40;\n", "  return t;\n")
    _, _, notes = ok(ans)
    assert any("outside the blocks" in x for x in notes)


def test_no_block_refused():
    assert "no SEARCH/REPLACE block" in fails("REPLACE strike.ts:368-383\n```ts\nfoo\n```\n")


@requires_node
def test_write_edits_all_or_nothing(tmp_path: Path):
    f = tmp_path / "x.ts"
    f.write_text(SRC, encoding="utf-8")
    entry: dict = {}
    bad = block("  return t + 40;\n", "  return t;\n") + block("absent\n", "y\n")
    r1 = writeback.write_edits(f, bad, False, entry)
    intact = f.read_text(encoding="utf-8") == SRC and (tmp_path / "x.ts.nemotron").exists()
    entry = {}
    r2 = writeback.write_edits(f, block("  return t + 40;\n", "  return t;\n"), False, entry)
    applied = "return t;\n" in f.read_text(encoding="utf-8") and not (tmp_path / "x.ts.nemotron").exists()
    assert r1.startswith("NOT APPLIED: block 2/2")
    assert intact
    assert r2.startswith("Applied")
    assert "+1 −1" in r2
    assert applied
    assert entry.get("edit_blocks") == 1


def test_output_path_missing_not_written(tmp_path: Path, settings: Settings):
    f = tmp_path / "neuf.ts"
    r = writeback.write_output(str(f), "MISSING: the signature of noteKill\n", False, {}, settings)
    assert r.startswith("NOT WRITTEN: the model reports")
    assert not f.exists()


def test_edit_path_absent_file_refused(tmp_path: Path, settings: Settings):
    target, msg = writeback.edit_target(str(tmp_path / "absent.ts"), settings)
    assert target is None
    assert "output_path" in msg


# --- Cases from real sessions: retyped quotes, shifted indentation, broken strings ----------------

TITLES = """describe('planche', () => {
  it('la planche a autant de cases que l’animation en lit', () => {
    expect(1).toBe(1);
  });
});
"""


def test_anchor_retyped_straight_apostrophe():
    a = block("  it('la planche a autant de cases que l'animation en lit', () => {\n    expect(1).toBe(1);\n",
              "  it('la planche a autant de cases que l'animation en lit', () => {\n    expect(2).toBe(2);\n")
    text, n, notes = ok(a, TITLES)
    assert n == 1
    assert "que l’animation en lit" in text
    assert "expect(2).toBe(2);" in text
    assert "l'animation" not in text
    assert any("typography" in x for x in notes)


def test_anchor_shifted_indentation():
    src = "function f() {\n    const a = 1;\n    return a;\n}\n"
    a = block("  const a = 1;\n  return a;\n", "  const a = 1;\n  const b = 2;\n  return a + b;\n")
    text, _, _ = ok(a, src)
    assert text == "function f() {\n    const a = 1;\n    const b = 2;\n    return a + b;\n}\n"


def test_nbsp_retyped_as_space():
    src = "// le nom « Inconnu » suit la langue\nconst u = 1;\n"
    text, _, _ = ok(block("// le nom « Inconnu » suit la langue\nconst u = 1;\n",
                          "// le nom « Inconnu » suit la langue\nconst u = 2;\n"), src)
    assert "« Inconnu »" in text
    assert "const u = 2;" in text


def test_anchor_unique_typography_but_twice_refused():
    src = "a\n  it’s here\nb\n    it’s here\n"
    assert "found 2 times" in fails(block("it's here\n", "x\n"), src)


def test_anchor_not_found_divergence_message():
    msg = fails(block("export function feedShowAt(t: number): number {\n  return t + 41;\n", "x\n"))
    assert "not found" in msg
    assert "its line 2" in msg
    assert "line 10" in msg
    assert "return t + 40;" in msg


def test_merged_jsdoc_refused():
    src = "/**\n * La même, des trames.\n */\nfunction g() {}\n"
    assert "not found" in fails(block("/** La même, des trames.\n */\n", "/** x */\n"), src)


@requires_node
def test_title_added_straight_apostrophe_escaped(tmp_path: Path):
    f = tmp_path / "x.test.ts"
    f.write_text(TITLES, encoding="utf-8")
    entry: dict = {}
    r = writeback.write_edits(f, block("  });\n});\n", "  });\n  it('pair d'un côté', () => {});\n});\n"), False, entry)
    text = f.read_text(encoding="utf-8")
    assert "it('pair d\\'un côté', () => {});" in text
    assert "straight apostrophe escaped" in r
    assert "SYNTAX ERROR" not in r


@requires_node
def test_syntax_line_found_through_a_symlinked_temp_dir(tmp_path: Path, monkeypatch):
    # macOS: /var/folders is a link to /private/var/folders, and node prints the real path.
    import tempfile

    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "link"))
    assert writeback._node_error("const a = 1;\nconst x = ;\n", ".js")[0] == 2


@requires_node
def test_other_syntax_error_reported(tmp_path: Path):
    f = tmp_path / "x.test.ts"
    f.write_text(TITLES, encoding="utf-8")
    entry: dict = {}
    r = writeback.write_edits(f, block("    expect(1).toBe(1);\n", "    const x = ;\n"), False, entry)
    text = f.read_text(encoding="utf-8")
    assert "const x = ;" in text
    assert "SYNTAX ERROR line 3" in r


def test_straight_apostrophe_in_existing_line_untouched(tmp_path: Path):
    src = 'const a = "l\'idée";\nconst b = 1;\n'
    f = tmp_path / "x.ts"
    f.write_text(src, encoding="utf-8")
    entry: dict = {}
    r = writeback.write_edits(f, block("const b = 1;\n", "const b = 2;\n"), False, entry)
    text = f.read_text(encoding="utf-8")
    assert text == 'const a = "l\'idée";\nconst b = 2;\n'
    assert "apostrophe escaped" not in r


@requires_node
def test_already_broken_file_not_checked(tmp_path: Path):
    f = tmp_path / "x.ts"
    f.write_text("const = ;\nconst b = 1;\n", encoding="utf-8")
    entry: dict = {}
    r = writeback.write_edits(f, block("const b = 1;\n", "const b = 2;\n"), False, entry)
    assert r.startswith("Applied")
    assert "SYNTAX" not in r


@requires_node
def test_typescript_enum_parameter_property_accepted(tmp_path: Path):
    src = "enum E { A }\nclass C { constructor(readonly s: 'a' | 'b') {} }\nconst b = 1;\n"
    f = tmp_path / "x.ts"
    f.write_text(src, encoding="utf-8")
    entry: dict = {}
    r = writeback.write_edits(f, block("const b = 1;\n", "const b = 2;\n"), False, entry)
    assert r.startswith("Applied")
    assert "SYNTAX" not in r


def test_blocks_removing_comment_noted(tmp_path: Path):
    src = "const a = 1;\n// keep this comment\nconst b = 2;\n"
    f = tmp_path / "x.ts"
    f.write_text(src, encoding="utf-8")
    entry: dict = {}
    r = writeback.write_edits(f, block("const a = 1;\n// keep this comment\n", "const a = 1;\n"), False, entry)
    assert "1 comment line(s) removed" in r
    assert "keep this comment" in r


@requires_node
def test_whole_file_loses_comment_header_restored(tmp_path: Path, settings: Settings):
    old = "// Generates the board.\n// Fourteen squares per skin.\n\nimport x from 'y';\nconst a = 1;\n"
    f = tmp_path / "x.ts"
    f.write_text(old, encoding="utf-8")
    entry: dict = {}
    r = writeback.write_output(str(f), "import x from 'y';\nconst a = 2;\n", False, entry, settings)
    text = f.read_text(encoding="utf-8")
    expected = "// Generates the board.\n// Fourteen squares per skin.\n\nimport x from 'y';\nconst a = 2;\n"
    assert text == expected
    assert "comment header restored (2 lines)" in r


@requires_node
def test_whole_file_header_rewritten_kept_loss_noted(tmp_path: Path, settings: Settings):
    old = "// Generates the board.\n// Fourteen squares per skin.\nconst a = 1;\n"
    f = tmp_path / "x.ts"
    f.write_text(old, encoding="utf-8")
    entry: dict = {}
    r = writeback.write_output(str(f), "// The board of bodies.\nconst a = 2;\n", False, entry, settings)
    text = f.read_text(encoding="utf-8")
    assert text.startswith("// The board of bodies.")
    assert "restored" not in r
    assert "2 comment line(s)" in r


@requires_node
def test_new_whole_file_syntax_checked(tmp_path: Path, settings: Settings):
    f = tmp_path / "neuf.test.ts"
    entry: dict = {}
    r = writeback.write_output(str(f), "it('d'abord', () => {});\n", False, entry, settings)
    text = f.read_text(encoding="utf-8")
    assert "it('d\\'abord', () => {});" in text
    assert "straight apostrophe escaped" in r


# --- Line endings ---------------------------------------------------------------------------------

def test_edit_keeps_crlf(tmp_path: Path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"a\r\nb\r\nc\r\n")
    r = writeback.write_edits(f, block("a\nb\n", "a\nB\nnew\n"), False, {})
    assert r.startswith("Applied")
    assert f.read_bytes() == b"a\r\nB\r\nnew\r\nc\r\n"


def test_edit_leaves_the_endings_of_untouched_lines_in_a_mixed_file(tmp_path: Path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"a\r\nb\r\nc\nd\r\ne")
    writeback.write_edits(f, block("a\nb\n", "a\nB\n"), False, {})
    assert f.read_bytes() == b"a\r\nB\r\nc\nd\r\ne"


@pytest.mark.parametrize("answer", ["a\nB\nc\n", "a\r\nB\r\nc\r\n"])
@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_whole_file_keeps_the_endings_of_the_file(tmp_path: Path, settings: Settings, answer, end):
    f = tmp_path / "a.txt"
    f.write_bytes(f"a{end}b{end}c{end}".encode())
    writeback.write_output(str(f), answer, False, {}, settings)
    assert f.read_bytes() == f"a{end}B{end}c{end}".encode()


def test_long_mixed_file_keeps_every_untouched_ending(tmp_path: Path):
    import random

    r = random.Random(35)
    n = 260
    lines = [r.choice(["", "x = 1", "}", "pass", f"line {i}"]) for i in range(n)]
    ends = [r.choice(["\r\n", "\n"]) for _ in range(n)]
    raw = "".join(l + e for l, e in zip(lines, ends, strict=True))
    k = r.randrange(5, n - 5)
    new = lines[:k] + ["CHANGED"] + lines[k + 1:]
    out = writeback._restore_endings("\n".join(new) + "\n", raw).splitlines(keepends=True)
    assert [i for i in range(n) if i != k and out[i][len(new[i]):] != ends[i]] == []


def test_shrunk_proposal_keeps_crlf(tmp_path: Path, settings: Settings):
    f = tmp_path / "a.txt"
    f.write_bytes(b"a\r\nb\r\nc\r\nd\r\n")
    r = writeback.write_output(str(f), "a\n", False, {}, settings)
    assert r.startswith("NOT REPLACED")
    assert (tmp_path / "a.txt.nemotron").read_bytes() == b"a\r\n"


def test_direct_writes_refuse_a_file_that_is_not_utf8(tmp_path: Path, settings: Settings):
    f = tmp_path / "old.txt"
    f.write_bytes("été\n".encode("cp1252"))
    entry: dict = {}
    out = writeback.write_output(str(f), "summer\n", False, entry, settings)
    assert out.startswith("REFUSED:") and "not valid UTF-8" in out and entry["error"] == "not_utf8"
    entry = {}
    out = writeback.write_edits(f, block("t", "summer"), False, entry)
    assert out.startswith("REFUSED:") and entry["error"] == "not_utf8"
    assert f.read_bytes() == "été\n".encode("cp1252") and not (tmp_path / "old.txt.nemotron").exists()
