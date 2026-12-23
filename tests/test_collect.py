import pytest

from nemotron_mcp.collect import collect, glob_regex

# Fake values, put together here so that no secret scanner takes this file for a leak.
RANDOM = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8s9T0"
PEM = "-----BEGIN {}PRIVATE KEY-----"


def test_glob_regex():
    rx = glob_regex("src/**/*.py")
    assert rx.fullmatch("src/a.py")
    assert rx.fullmatch("src/x/y/a.py")
    assert not rx.fullmatch("src/a.ts")
    assert glob_regex("*.md").fullmatch("README.md")
    assert not glob_regex("*.md").fullmatch("docs/README.md")


def make_project(root):
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_text("print('a')\n", encoding="utf-8")
    (root / "src" / "b.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    (root / ".env").write_text("TOKEN=s3cr3t-value\n", encoding="utf-8")
    (root / "node_modules" / "dep").mkdir(parents=True)
    (root / "node_modules" / "dep" / "index.js").write_text("module.exports = 1\n", encoding="utf-8")
    (root / "package-lock.json").write_text("{}\n", encoding="utf-8")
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


@pytest.mark.parametrize("secret, kind", [
    (PEM.format("") + "\n" + RANDOM, "private key"),
    (PEM.format("RSA ") + "\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,0A\n\n" + RANDOM, "private key"),
    (PEM.format("") + "\\n" + RANDOM, "private key"),  # on one line, as in a JSON file
    ("AKIA" + "Q3EGZ7XK2MWT5RNB", "AWS access key"),
    ("ghp_" + RANDOM[:36], "GitHub token"),
    ("github_pat_" + RANDOM * 2, "GitHub token"),
    ("glpat-" + RANDOM[:20], "GitLab token"),
    ("xoxb-" + RANDOM, "Slack token"),
    ("sk_live_" + RANDOM[:24], "Stripe key"),
    ("AIza" + RANDOM[:35], "Google API key"),
    ("nvapi-" + RANDOM * 2, "NVIDIA key"),
    ("sk-ant-" + "api03-" + RANDOM * 2, "Anthropic key"),
    ("sk-" + "proj-" + RANDOM * 2, "OpenAI key"),
    ("npm_" + RANDOM[:36], "npm token"),
])
def test_file_containing_a_secret_is_not_sent(isolated_home, secret, kind):
    root = make_project(isolated_home / "project")
    (root / "src" / "settings.py").write_text(f"DEBUG = 1\nKEY = '{secret}'\n", encoding="utf-8")
    out = collect([str(root)], numbered=True, max_chars=1_000_000)
    assert RANDOM[:16] not in out.text and secret not in out.text
    assert "a.py" in out.text
    note = next(n for n in out.notes if "secret" in n)
    assert f"settings.py:2 ({kind})" in note and secret not in note


def test_utf16_file_containing_a_secret_is_not_sent(isolated_home):
    root = make_project(isolated_home / "project")
    f = root / "notes.txt"
    f.write_text("token: ghp_" + RANDOM[:36] + "\n", encoding="utf-16")
    out = collect([str(f)], numbered=False, max_chars=1_000_000)
    assert "REFUSED (contains a secret)" in out.text and not out.lines


def test_explicit_file_containing_a_secret_is_not_sent(isolated_home):
    root = make_project(isolated_home / "project")
    f = root / "src" / "settings.py"
    f.write_text("KEY = 'ghp_" + RANDOM[:36] + "'\n", encoding="utf-8")
    out = collect([str(f)], numbered=False, max_chars=1_000_000)
    assert RANDOM[:16] not in out.text and not out.lines
    assert "REFUSED (contains a secret)" in out.text


@pytest.mark.parametrize("text", [
    f"if text.startswith('{PEM.format('')}'): raise ValueError('a private key')",
    "AWS_ACCESS_KEY_ID=AKIA" + "IOSFODNN7EXAMPLE",
    "GITHUB_TOKEN=ghp_" + "x" * 36,
    "NVIDIA_API_KEY=nvapi-...",
    ".sk-loading-placeholder-with-a-very-long-class-name-for-cards { color: red }",
    "-----BEGIN PUBLIC KEY-----\n" + RANDOM,
])
def test_placeholders_and_code_about_secrets_are_sent(isolated_home, text):
    root = make_project(isolated_home / "project")
    f = root / "src" / "doc.md"
    f.write_text(text + "\n", encoding="utf-8")
    assert text in collect([str(f)], numbered=False, max_chars=1_000_000).text


def test_home_walk_skips_appdata_and_library(isolated_home):
    for rel in ("AppData/Roaming/tool/conf.txt", "Library/LaunchAgents/a.plist", "proj/a.py"):
        (isolated_home / rel).parent.mkdir(parents=True, exist_ok=True)
        (isolated_home / rel).write_text("x = 1\n", encoding="utf-8")
    out = collect([str(isolated_home)], numbered=False, max_chars=1_000_000)
    assert "a.py" in out.text and "conf.txt" not in out.text and "a.plist" not in out.text


def test_walk_inside_a_hidden_home_folder_keeps_subfolders(isolated_home):
    for rel in (".config/app/sub/x.py", "AppData/Roaming/tool/sub/y.py", "Library/Mobile Documents/proj/sub/z.py"):
        (isolated_home / rel).parent.mkdir(parents=True, exist_ok=True)
        (isolated_home / rel).write_text("x = 1\n", encoding="utf-8")
    for folder, name in ((".config/app", "x.py"), ("AppData/Roaming/tool", "y.py"),
                         ("Library/Mobile Documents/proj", "z.py")):
        out = collect([str(isolated_home / folder)], numbered=False, max_chars=1_000_000)
        assert name in out.text, folder


def test_files_that_are_not_utf8_are_sent_and_named(isolated_home):
    root = make_project(isolated_home / "project")
    for i in range(7):
        (root / "src" / f"old{i}.txt").write_bytes("été\r\nfin\n".encode("cp1252"))
    out = collect([str(root / "src")], numbered=False, max_chars=1_000_000)
    assert "--- FILE: " + str(root / "src" / "old6.txt") + " ---\nt\nfin\n" in out.text
    note = next(n for n in out.notes if "UTF-8" in n)
    assert note.startswith("7 file(s) not valid UTF-8") and note.endswith("old4.txt and 2 more")
    assert "old5.txt" not in note


def test_utf8_files_get_no_encoding_note(isolated_home):
    root = make_project(isolated_home / "project")
    (root / "src" / "fr.txt").write_text("été\n", encoding="utf-8")
    out = collect([str(root / "src")], numbered=False, max_chars=1_000_000)
    assert "été" in out.text and not any("UTF-8" in n for n in out.notes)


def test_file_refused_for_a_secret_gets_no_encoding_note(isolated_home):
    root = make_project(isolated_home / "project")
    f = root / "notes.txt"
    f.write_text("token: ghp_" + RANDOM[:36] + "\n", encoding="utf-16")
    out = collect([str(f)], numbered=False, max_chars=1_000_000)
    assert not any("UTF-8" in n for n in out.notes)


@pytest.mark.parametrize("paths", [
    ["{root}/src", "{root}/src/a.py"],
    ["{root}/src/a.py", "{root}/src"],
    ["{root}/src/*.py", "{root}/**/a.py"],
    ["{root}/src/a.py", "{root}/src/../src/a.py", "{root}/src/b.py"],
])
def test_file_reached_twice_is_sent_once(isolated_home, paths):
    root = make_project(isolated_home / "project")
    out = collect([p.format(root=root) for p in paths], numbered=True, max_chars=1_000_000)
    assert out.text.count("1\tprint('a')") == 1 and out.text.count("--- FILE:") == 2
    assert out.raw_chars == len("print('a')\n") + len("x = 1\ny = 2\n")
    assert out.notes == ["2 file(s), 0k characters"]


def test_file_reached_twice_counts_once_against_the_budget(isolated_home):
    root = make_project(isolated_home / "project")
    a = str(root / "src" / "a.py")
    out = collect([a, a, a], numbered=False, max_chars=15)
    assert out.text.count("--- FILE:") == 1 and not any("budget" in n for n in out.notes)
