from nemotron_mcp.collect import collect, glob_regex


def test_glob_regex():
    rx = glob_regex("src/**/*.py")
    assert rx.fullmatch("src/a.py")
    assert rx.fullmatch("src/x/y/a.py")
    assert not rx.fullmatch("src/a.ts")
    assert glob_regex("*.md").fullmatch("README.md")
    assert not glob_regex("*.md").fullmatch("docs/README.md")


def make_project(root):
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_text("print('a')\n")
    (root / "src" / "b.py").write_text("x = 1\ny = 2\n")
    (root / ".env").write_text("TOKEN=s3cr3t-value\n")
    (root / "node_modules" / "dep").mkdir(parents=True)
    (root / "node_modules" / "dep" / "index.js").write_text("module.exports = 1\n")
    (root / "package-lock.json").write_text("{}\n")
    (root / "logo.png").write_bytes(b"\x89PNG\0\0")
    return root


def test_folder_skips_secrets_dependencies_and_binaries(isolated_home):
    root = make_project(isolated_home / "project")
    out = collect([str(root)], numbered=True, max_chars=1_000_000)
    assert "--- FILE:" in out.text and "a.py" in out.text and "b.py" in out.text
    assert "s3cr3t" not in out.text and "module.exports" not in out.text
    assert any("sensitive" in n for n in out.notes)


def test_explicit_secret_is_refused(isolated_home):
    root = make_project(isolated_home / "project")
    out = collect([str(root / ".env")], numbered=False, max_chars=1_000_000)
    assert "s3cr3t" not in out.text
    assert "REFUSED (sensitive file)" in out.text


def test_lines_are_numbered_for_citations(isolated_home):
    root = make_project(isolated_home / "project")
    out = collect([str(root / "src" / "b.py")], numbered=True, max_chars=1_000_000)
    assert "1\tx = 1\n2\ty = 2" in out.text
    assert out.raw_chars == len("x = 1\ny = 2\n")


def test_glob_and_budget(isolated_home):
    root = make_project(isolated_home / "project")
    out = collect([f"{root}/src/*.py"], numbered=False, max_chars=15)
    assert out.text.count("--- FILE:") == 1
    assert any("budget" in n for n in out.notes)
