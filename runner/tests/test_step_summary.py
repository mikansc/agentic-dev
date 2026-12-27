from pathlib import Path

import pytest

from agentic_runner.tools.step_summary import (
    MAX_TOOL_TARGET_CHARS,
    OUTSIDE_REPO,
    UNKNOWN_DIR,
    TargetSummary,
    describe_command,
    describe_target,
    folder_after,
    summarize_command,
    summarize_target,
)

REPO = Path("/work/repo")


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ('git commit -m "texto"', "git commit"),
        ("git commit -m 'a | b && c'", "git commit"),
        ('FOO=1 BAR="x y" uv run pytest -q', "uv run"),
        ("git status | head", "git status"),
        ("npm test && npm run build", "npm test"),
        ("git log; git diff", "git log"),
        ("pytest -q > out.txt 2>&1", "pytest"),
        ("ls -la", "ls"),
        ("git -C repo status", "git"),
        ("/usr/bin/git push origin main", "git push"),
        ("echo hi\nrm -rf x", "echo"),
        ('git commit -m "unbalanced', "git commit"),
        ("FOO=1", None),
        ("", None),
        (None, None),
    ],
)
def test_bash_keeps_program_and_known_subcommand_only(command: object, expected: str | None) -> None:
    assert summarize_command(command) == expected


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("cd x && pytest", "pytest"),
        ("cd x; pytest -q", "pytest"),
        ("export A=1 && cd x && pushd y && uv run pytest", "uv run"),
        ("pushd x && make test", "make test"),
        ("cd a && cd b ; export C=1 ; npm test", "npm test"),
        ("cd x\npytest", "pytest"),
        ("cd x\n\nexport A=1\ngit status", "git status"),
        ("cd x && \\\n  pytest", "pytest"),
        ("# nota\ncd x && pytest", "pytest"),
        ("cd x # entra\nls", "ls"),
        ("cd pasta", "cd"),
        ("export FOO=1", "export"),
        ("cd a && export B=1", "cd"),
        ("git status && cd x && ls", "git status"),
        ("cd x | pytest", "cd"),
        ("cd x && pytest | tee out", "pytest"),
        ("FOO=1 cd x && BAR=2 pytest", "pytest"),
        ("cd 'a b' && pytest", "pytest"),
        ("(cd x && pytest)", None),
        ('git commit -m "a; b && c"', "git commit"),
        ("pytest -q > out.txt 2>&1", "pytest"),
        ("pytest 2>/dev/null &", "pytest"),
        ("cd x || pytest", "cd"),
        ("ls", "ls"),
        ("rg -n foo src", "rg"),
        ("rtk git status", "rtk git"),
    ],
)
def test_prefixes_are_skipped_up_to_the_real_command(command: str, expected: str | None) -> None:
    assert summarize_command(command) == expected


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("cat pasta/arquivo.py", "cat pasta/arquivo.py"),
        ("cat -n pasta/arquivo.py", "cat pasta/arquivo.py"),
        ("cat /work/repo/src/a.py", "cat src/a.py"),
        ("export A=1 && cat src/a.py", "cat src/a.py"),
        ("cat a.py b.py", "cat a.py b.py"),
        ("cat a.py a.py ./a.py", "cat a.py"),
        ("sed -n '1,40p' arq", "sed arq"),
        ("sed -n 1,40p arq", "sed arq"),
        ("sed 's/a/b/g' arq", "sed arq"),
        ("sed -e 's/a/b/' -e 's/c/d/' a b", "sed a b"),
        ("sed --expression='p' a", "sed a"),
        ("sed --expression p a", "sed a"),
        ("sed -f script.sed a", "sed a"),
        ("sed -ne p a", "sed a"),
        ("sed -i.bak 's/a/b/' a", "sed a"),
        ("sed -i 's/a/b/' a", "sed a"),
        ("sed -i '' 's/a/b/' a", "sed a"),
        ("sed -i .bak 's/a/b/' a", "sed a"),
        ('sed -I "" s/secret/x/ f.py', "sed f.py"),
        ("sed -I .bak s/x/y/ f.py", "sed f.py"),
        ("sed -I.bak 's/a/b/' a", "sed a"),
        ("sed -I 's/a/b/' a", "sed a"),
        ("sed -E -n '1,5p' -- a", "sed a"),
        ("head -n 20 a.py", "head a.py"),
        ("head -n20 a.py", "head a.py"),
        ("head -20 a.py", "head a.py"),
        ("head --lines 5 a.py", "head a.py"),
        ("head --lines=5 a.py", "head a.py"),
        ("head -qn 5 a.py b.py", "head a.py b.py"),
        ("tail -f -n +5 log.txt", "tail log.txt"),
        ("tail -c 100 a.py", "tail a.py"),
        ("nl -ba -w 3 a.py", "nl a.py"),
        ("nl -b a -s : a.py", "nl a.py"),
        ("rtk read src/a.py", "rtk read src/a.py"),
        ("rtk read -l aggressive -m 50 src/a.py", "rtk read src/a.py"),
        ("rtk read --head-lines 10 --tail-lines 5 -n src/a.py src/b.py", "rtk read src/a.py src/b.py"),
        ("cat a.py > saida.txt", "cat a.py"),
        ("cat a.py >> saida.txt 2>&1", "cat a.py"),
        ("cat > arquivo", "cat"),
        ("cat >> arquivo", "cat"),
        ("cat < entrada.txt", "cat"),
        ("cat <<EOF\ntexto\nEOF", "cat"),
        ("cat a.py | head -5", "cat a.py"),
        ("cat a.py && echo ok", "cat a.py"),
        ("cat 'com espaco.py'", "cat com espaco.py"),
        ("cat /etc/hosts", "cat (fora do repo)"),
        ("cat /etc/hosts /etc/passwd", "cat (fora do repo)"),
        ("cat a.py /etc/hosts", "cat a.py (fora do repo)"),
        ("cat ../outro/x", "cat (fora do repo)"),
        ("cat", "cat"),
        ("cat -", "cat"),
        ("cat -n", "cat"),
        ("head -n", "head"),
        ("sed -n '1p'", "sed"),
        ("rtk read", "rtk read"),
        ("rtk git status", "rtk git"),
    ],
)
def test_reading_commands_show_the_files_and_nothing_else(command: str, expected: str) -> None:
    assert summarize_command(command, REPO) == expected


@pytest.mark.parametrize(
    "command",
    [
        "cat $ARQ",
        'cat "$DIR/a.py"',
        "cat `ls`",
        "cat $(ls)",
        "cat src/*.py",
        "cat a?.py",
        "cat a[12].py",
        "cat {a,b}.py",
        "cat ~/a.py",
        "cat a.py $ARQ",
        "sed -n 1p *.py",
    ],
)
def test_a_dynamic_operand_reduces_the_target_to_the_program(command: str) -> None:
    assert summarize_command(command, REPO) == command.split()[0]


def test_quoted_and_escaped_literals_are_not_dynamic() -> None:
    assert summarize_command("cat 'a*b.py' 'x$y'", REPO) == "cat a*b.py x$y"
    assert summarize_command("cat a\\ b.py", REPO) == "cat a b.py"
    assert summarize_command("cat a~b", REPO) == "cat a~b"
    assert summarize_command("cat \\$X", REPO) == "cat $X"


def test_a_value_option_does_not_leak_its_argument() -> None:
    assert summarize_command("head -n $N a.py", REPO) == "head a.py"
    assert summarize_command("sed -n \"${A},${B}p\" a.py", REPO) == "sed a.py"


def test_many_files_are_listed_up_to_the_cap_by_whole_paths() -> None:
    names = [f"src/modulo_{i:02d}.py" for i in range(30)]
    summary = describe_command("cat " + " ".join(names), REPO)
    assert summary is not None and summary.truncated is True
    assert len(summary.text) <= MAX_TOOL_TARGET_CHARS
    shown, _, rest = summary.text.partition(" (+")
    kept = shown.split()[1:]
    assert kept == names[: len(kept)]  # whole paths, in order
    assert rest == f"{len(names) - len(kept)})"
    # One more path would not have fit.
    assert len(f"cat {' '.join(names[: len(kept) + 1])} (+{len(names) - len(kept) - 1})") > MAX_TOOL_TARGET_CHARS


def test_files_right_at_the_cap_are_not_marked() -> None:
    path = "d/" + "x" * 194  # "cat " + path is exactly 200 chars
    exact = describe_command(f"cat {path}", REPO)
    assert exact == TargetSummary(f"cat {path}", truncated=False) and len(exact.text) == MAX_TOOL_TARGET_CHARS
    over = describe_command(f"cat {path}y", REPO)
    assert over == TargetSummary("cat (+1)", truncated=True)


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("cd src && cat a.py", "cat src/a.py"),
        ("cd src; cat a.py", "cat src/a.py"),
        ("cd src\ncat a.py", "cat src/a.py"),
        ("cd src && cd pkg && cat a.py", "cat src/pkg/a.py"),
        ("cd src && cd .. && cat a.py", "cat a.py"),
        ("cd src && cat ../a.py", "cat a.py"),
        ("pushd src && cat a.py", "cat src/a.py"),
        ("pushd -n src && cat a.py", "cat a.py"),
        ("cd -P src && cat a.py", "cat src/a.py"),
        ("cd -- src && sed -n 1p a.py", "sed src/a.py"),
        ("export A=1 && cd src && rtk read a.py", "rtk read src/a.py"),
        ("cd /work/repo/src && cat a.py", "cat src/a.py"),
        ("cd src && cat /work/repo/b.py", "cat b.py"),
        ("cd src && head -n 5 a.py b.py", "head src/a.py src/b.py"),
        ("cd .. && cat a.py", "cat (fora do repo)"),
        ("cd /etc && cat hosts", "cat (fora do repo)"),
        ("cd /tmp && cd /work/repo/src && cat a.py", "cat src/a.py"),
        ("cd $DIR && cat a.py", "cat"),
        ('cd "$(git rev-parse --show-toplevel)" && cat a.py', "cat"),
        ("cd ~/x && cat a.py", "cat"),
        ("cd src/* && cat a.py", "cat"),
        ("cd && cat a.py", "cat"),
        ("cd - && cat a.py", "cat"),
        ("pushd +1 && cat a.py", "cat"),
        ("cd $DIR && cat /etc/hosts", "cat (fora do repo)"),
        ("cd $DIR && cd /work/repo/src && cat a.py", "cat src/a.py"),
        ("cd $DIR && cd sub && cat a.py", "cat"),
        ("cd src && pytest", "pytest"),
        ("cd src && git status", "git status"),
        ("cd src", "cd"),
        ("cd src && ls && cat a.py", "ls"),
    ],
)
def test_a_static_cd_moves_the_folder_relative_paths_are_read_from(command: str, expected: str) -> None:
    assert summarize_command(command, REPO) == expected


def test_the_starting_folder_comes_from_the_caller() -> None:
    sub = REPO / "src"
    assert summarize_command("cat a.py", REPO, sub) == "cat src/a.py"
    assert summarize_command("cd pkg && cat a.py", REPO, sub) == "cat src/pkg/a.py"
    assert summarize_command("cat a.py", REPO, Path("src")) == "cat src/a.py"  # relative to the repository
    assert summarize_command("cat a.py", REPO, Path("/etc")) == "cat (fora do repo)"
    assert summarize_command("cat a.py", REPO, None) == "cat a.py"


def test_an_unknown_folder_shows_only_the_program_for_relative_paths() -> None:
    assert summarize_command("cat a.py", REPO, UNKNOWN_DIR) == "cat"
    assert summarize_command("cat /work/repo/a.py /etc/hosts", REPO, UNKNOWN_DIR) == "cat a.py (fora do repo)"
    assert summarize_command("cat a.py /etc/hosts", REPO, UNKNOWN_DIR) == "cat"  # all or nothing
    assert summarize_command("cd /work/repo/src && cat a.py", REPO, UNKNOWN_DIR) == "cat src/a.py"
    assert summarize_command("cd x && cat a.py", REPO, UNKNOWN_DIR) == "cat"
    assert summarize_command("pytest", REPO, UNKNOWN_DIR) == "pytest"


def test_agy_run_command_cwd_wins_over_the_callers_folder() -> None:
    tool_input = {"CommandLine": "cat a.py", "Cwd": "/work/repo/docs"}
    assert describe_target("run_command", tool_input, REPO) == TargetSummary("cat docs/a.py")
    assert describe_target("run_command", tool_input, REPO, REPO / "other") == TargetSummary("cat docs/a.py")
    assert describe_target("run_command", {"CommandLine": "cat a.py", "Cwd": ""}, REPO) == TargetSummary("cat a.py")
    assert describe_target("run_command", {"CommandLine": "cat a.py", "Cwd": 3}, REPO) == TargetSummary("cat a.py")
    assert describe_target("run_command", {"CommandLine": "cd x && cat a.py", "Cwd": "/work/repo/d"}, REPO) == (
        TargetSummary("cat d/x/a.py")
    )
    assert describe_target("Bash", {"command": "cat a.py"}, REPO, REPO / "d") == TargetSummary("cat d/a.py")


def test_a_failure_following_a_cd_leaves_the_folder_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("agentic_runner.tools.step_summary._after_cd", boom)
    assert summarize_command("cd x && cat a.py", REPO) == "cat"
    assert summarize_command("cd x && pytest", REPO) == "pytest"


def test_the_files_are_unknown_without_a_repository() -> None:
    assert summarize_command("cat a.py", None) == "cat"


def test_a_failure_reading_the_files_keeps_the_program(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("agentic_runner.tools.step_summary._read_operands", boom)
    assert summarize_command("cd x && cat a.py", REPO) == "cat"
    assert describe_target("Bash", {"command": "sed -n 1p a.py"}, REPO) == TargetSummary("sed")


def test_lexer_failure_falls_back_to_the_first_line_program(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_command: str) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("agentic_runner.tools.step_summary._tokenize", boom)
    assert summarize_command("FOO=1 git commit -m x && git push") == "git commit"
    assert summarize_command("cd x && pytest") == "cd"  # the old reading, never an error


def test_unknown_program_never_records_its_arguments() -> None:
    assert summarize_command("curl -H 'Authorization: x' https://a.b") == "curl"
    assert summarize_command("mytool secret-arg") == "mytool"


def test_file_tools_use_repo_relative_paths() -> None:
    assert summarize_target("Read", {"file_path": "/work/repo/src/a.py"}, REPO) == "src/a.py"
    assert summarize_target("Edit", {"file_path": "src/b.py"}, REPO) == "src/b.py"
    assert summarize_target("NotebookEdit", {"notebook_path": "/work/repo/n.ipynb"}, REPO) == "n.ipynb"
    assert summarize_target("Grep", {"pattern": "secret", "path": "/work/repo/src"}, REPO) == "src"
    assert summarize_target("Grep", {"pattern": "secret"}, REPO) is None


def test_paths_outside_the_repo_are_masked() -> None:
    assert summarize_target("Read", {"file_path": "/etc/passwd"}, REPO) == OUTSIDE_REPO
    assert summarize_target("Read", {"file_path": "../other/x"}, REPO) == OUTSIDE_REPO
    assert summarize_target("Write", {"file_path": "/work/repository/x"}, REPO) == OUTSIDE_REPO
    assert summarize_target("Read", {"file_path": "/work/repo/a.py"}, None) == OUTSIDE_REPO


def test_other_tools_record_only_their_name() -> None:
    assert summarize_target("Skill", {"skill": "review"}, REPO) is None
    assert summarize_target("mcp__agentic-dev__get_card", {"card_id": "x"}, REPO) is None
    assert summarize_target("WebSearch", {"query": "q"}, REPO) is None
    assert summarize_target("Bash", "not a dict", REPO) is None


def test_agy_tools_are_summarized() -> None:
    assert summarize_target("run_command", {"CommandLine": "rtk git status"}, REPO) == "rtk git"
    assert summarize_target("run_command", {"command": "uv run pytest -q"}, REPO) == "uv run"
    assert summarize_target("view_file", {"AbsolutePath": "/work/repo/src/a.py"}, REPO) == "src/a.py"
    assert summarize_target("read_file", {"Path": "/work/repo/src/b.py"}, REPO) == "src/b.py"
    assert summarize_target("write_to_file", {"TargetFile": "/work/repo/new.py"}, REPO) == "new.py"
    assert summarize_target("write_file", {"Path": "out.txt"}, REPO) == "out.txt"
    assert summarize_target("replace_file_content", {"TargetFile": "/work/repo/x.py"}, REPO) == "x.py"
    assert summarize_target("multi_replace_file_content", {"TargetFile": "/etc/passwd"}, REPO) == OUTSIDE_REPO
    assert summarize_target("edit_file", {"Path": "y.py"}, REPO) == "y.py"
    assert summarize_target("list_dir", {"DirectoryPath": "/work/repo/src"}, REPO) == "src"
    assert summarize_target("find_by_name", {"SearchDirectory": "/work/repo/tests"}, REPO) == "tests"
    assert summarize_target("grep_search", {"SearchPath": "/work/repo/app"}, REPO) == "app"
    assert summarize_target("grep_search", {"Query": "foo"}, REPO) is None


@pytest.mark.parametrize(
    ("command", "start", "expected"),
    [
        ("cd backend", None, Path("backend")),
        ("cd backend && pytest", None, Path("backend")),
        ("cd backend; ls", None, Path("backend")),
        ("cd backend\nls", None, Path("backend")),
        ("cd a && cd b", None, Path("a/b")),
        ("cd a/b && cd ..", None, Path("a")),
        ("cd backend", Path("src"), Path("src/backend")),
        ("cd ..", Path("src"), None),
        ("cd /work/repo/src", None, Path("src")),
        ("cd /work/repo", Path("src"), None),
        ("cd -P -- src", None, Path("src")),
        ("export A=1 && cd src && ls", None, Path("src")),
        ("FOO=1 cd src", None, Path("src")),
        ("pushd src", None, Path("src")),
        ("pushd -n src", None, None),
        ("cd src > /dev/null 2>&1", None, Path("src")),
        ("ls", Path("src"), Path("src")),
        ("ls", None, None),
        ("cd src && pytest | tee out.txt", None, Path("src")),
        ("cd src && cat a.py | head", None, Path("src")),
        ("cd src && echo cd x", None, Path("src")),
        ("git cd x", None, None),
        ("cd src <<< dados", None, Path("src")),
        ("cat <<EOF\nolá\nEOF", Path("src"), Path("src")),
        ("cd src && cat <<EOF\nolá\nEOF", None, Path("src")),
    ],
)
def test_the_folder_after_a_static_cd_is_relative_to_the_repository(
    command: str, start: Path | None, expected: Path | None
) -> None:
    assert folder_after(command, REPO, start) == expected


@pytest.mark.parametrize("command", ["cd ../..", "cd /etc", "cd src && cd /tmp", "cd /work/other", "cd /work/repo/../x"])
def test_a_cd_out_of_the_repository_goes_back_to_the_root(command: str) -> None:
    assert folder_after(command, REPO, Path("src")) is None


@pytest.mark.parametrize(
    "command",
    [
        "cd $DIR",
        'cd "$(git rev-parse --show-toplevel)"',
        "cd ~/x",
        "cd src/*",
        "cd",
        "cd -",
        "cd src && cd $DIR",
        "pushd",
        "pushd +1",
        "popd",
        "cd a && popd",
    ],
)
def test_a_dynamic_or_unreadable_cd_leaves_the_folder_unknown(command: str) -> None:
    assert folder_after(command, REPO, None) is UNKNOWN_DIR


@pytest.mark.parametrize(
    "command",
    [
        "cd src | tee x",
        "ls | cd src",
        "cd src || echo falhou",
        "ls || cd src",
        "cd src &",
        "ls & cd src",
        "(cd src && ls)",
        "echo $(cd src && pwd)",
        "if cd src; then ls; fi",
        "for d in a b; do cd $d; done",
        "while true; do cd src; done",
        "{ cd src; }",
        "builtin cd src",
        "command cd src",
        "cat <<EOF\ncd src\nEOF",
        "cd a && cat <<'EOF'\nfoo\ncd b\nEOF",
        "time cd src",
        "if [ -d x ]; then echo hi; cd src; fi",
        "if test -d src\nthen\n  cd src\nfi",
        "for f in a b; do\n  cd src\ndone",
        "while true\ndo\n  ls\n  cd src\ndone",
        "until false; do ls; cd src; done",
        "if true; then if true; then ls; fi; cd src; fi",
        "if true; then ls; else\n  cd src\nfi",
        "{ ls; cd src; }",
    ],
)
def test_a_cd_that_may_not_move_this_shell_leaves_the_folder_unknown(command: str) -> None:
    assert folder_after(command, REPO, None) is UNKNOWN_DIR


@pytest.mark.parametrize(
    "command",
    [
        "if [ -d x ]; then ls; fi; cd src",
        "for f in a b; do\n  ls\ndone\ncd src",
        "if true; then if true; then ls; fi; fi\ncd src",
        "echo if; cd src",
    ],
)
def test_a_cd_after_a_closed_block_still_moves_the_folder(command: str) -> None:
    assert folder_after(command, REPO, None) == Path("src")


def test_an_unknown_folder_becomes_known_only_by_a_static_absolute_cd() -> None:
    assert folder_after("ls", REPO, UNKNOWN_DIR) is UNKNOWN_DIR
    assert folder_after("cd src", REPO, UNKNOWN_DIR) is UNKNOWN_DIR
    assert folder_after("cd /work/repo/src", REPO, UNKNOWN_DIR) == Path("src")
    assert folder_after("cd /work/repo", REPO, UNKNOWN_DIR) is None


def test_the_folder_stays_put_without_a_command_or_a_repository() -> None:
    assert folder_after(None, REPO, Path("src")) == Path("src")
    assert folder_after("cd x", None, Path("src")) == Path("src")


def test_a_failure_following_the_folder_leaves_it_unknown_only_when_a_cd_is_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*_args: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("agentic_runner.tools.step_summary._tokenize", boom)
    assert folder_after("cd x", REPO, None) is UNKNOWN_DIR
    assert folder_after("pytest", REPO, Path("src")) == Path("src")
