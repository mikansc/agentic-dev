import asyncio
import logging
import signal
import socket
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.logging import RichHandler

from agentic_runner import __version__
from agentic_runner.client import AuthenticationError, RunnerClient, RunnerOutdatedError
from agentic_runner.executor import DEFAULT_AGENT_COMMAND, DEFAULT_DATA_DIR, Executor
from agentic_runner.tools.command_policy import CommandPolicy, PolicyError, load_policy

app = typer.Typer(help="Agentic Dev Local Runner — executes agent jobs on this machine.", no_args_is_help=True)
console = Console()
PERMISSIONS_FILE = "permissions.toml"


@app.command()
def start(
    token: Annotated[str, typer.Option("--token", "-t", envvar="AGENTIC_RUNNER_TOKEN", help="Personal token of the runner owner, with the `runner` scope.")],
    server_url: Annotated[
        str, typer.Option("--server-url", "-s", envvar="AGENTIC_SERVER_URL", help="Cloud backend URL (ws/wss/http/https).")
    ] = "ws://localhost:8000",
    root_dir: Annotated[
        Path, typer.Option(
            "--root",
            "-r",
            help=(
                "Folder holding the projects' clones: each project is served from <root>/<repo>, whose origin"
                " must be the project's repository. The clones are only the origin: card and epic jobs run in"
                " their own git worktrees (under --data-dir) and never change a clone's branch or files."
            ),
            file_okay=False,
            exists=True,
        )
    ] = Path("."),
    name: Annotated[str, typer.Option("--name", "-n", help="Runner name shown in the UI.")] = socket.gethostname(),
    agent_command: Annotated[
        str,
        typer.Option(
            "--agent-command",
            envvar="AGENTIC_AGENT_COMMAND",
            help=(
                "Shell template used to run an agent. Placeholders: {prompt} {model} {name} (already shell-quoted) {model_flags} (`--model <id>`, empty without a model)"
                " and {tool_flags}: for agents without write access it blocks the edit tools, allows read"
                " commands (git, gh, ls, grep, ..., with and without `rtk`) and denies the ones with effects"
                " outside the worktree (git push, gh pr create, gh api, * publish); for agents with write access"
                " it accepts edits inside the repository, allows every shell command and skips Claude Code user"
                " settings. A denied action fails a write agent. See --permissions-file and the README."
            ),
        ),
    ] = DEFAULT_AGENT_COMMAND,
    data_dir: Annotated[
        Path,
        typer.Option(
            "--data-dir",
            envvar="AGENTIC_RUNNER_DATA_DIR",
            help=(
                "Runner data directory: holds the git worktrees of the jobs (worktrees/<project>/cards/<card>,"
                " worktrees/<project>/epics/<epic>) and the discover worktree of each project."
            ),
            file_okay=False,
        ),
    ] = DEFAULT_DATA_DIR,
    permissions_file: Annotated[
        Path | None,
        typer.Option(
            "--permissions-file",
            envvar="AGENTIC_RUNNER_PERMISSIONS",
            help=(
                "TOML file that adds shell command prefixes to the agents' permissions: \\[read_only] allow / deny"
                " for agents without write access and \\[write] deny for agents with write access. It only adds"
                " to the defaults. Default: <data-dir>/permissions.toml, when it exists. An invalid file stops"
                " the runner."
            ),
            dir_okay=False,
        ),
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """Connect to the control plane (outbound WebSocket only) and execute dispatched jobs."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        handlers=[RichHandler(console=console, show_path=False)],
    )
    root = root_dir.expanduser().resolve()
    data = data_dir.expanduser().resolve()
    console.print(f"[bold]agentic-runner[/] {__version__} · root [cyan]{root}[/] · name [cyan]{name}[/]")
    policy = _load_policy(permissions_file, data)

    def status(text: str) -> None:
        console.log(f"[dim]status:[/] {text}")

    async def emit_logs_locally(client: RunnerClient, message: dict[str, object]) -> None:
        if message.get("type") == "LOG_STREAM" and verbose:
            console.out(str(message.get("chunk", "")), end="")
        await client.send(message)

    def make_executor(client: RunnerClient) -> Executor:
        return Executor(
            client.root_dir, lambda m: emit_logs_locally(client, m), agent_command=agent_command, data_dir=data,
            policy=policy,
        )

    async def main() -> None:
        # FR-040: each clone forgets its deleted job worktrees when its first job resolves it (Executor).
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        client = RunnerClient(server_url, token, name, make_executor, root_dir=root, on_status=status)
        await client.run_forever(stop)

    try:
        asyncio.run(main())
    except RunnerOutdatedError as exc:
        console.print(f"[red]{exc}[/] — e.g. `uv sync` in the runner directory, then start again.")
        raise typer.Exit(code=2) from exc
    except AuthenticationError as exc:
        console.print(f"[red]Authentication failed:[/] {exc}")
        raise typer.Exit(code=2) from exc
    console.print("Runner stopped.")


def _load_policy(permissions_file: Path | None, data_dir: Path) -> CommandPolicy:
    """The agents' command policy: the given file, else `<data-dir>/permissions.toml` if it exists (ADR-0020)."""
    default = data_dir / PERMISSIONS_FILE
    path = permissions_file.expanduser() if permissions_file else (default if default.is_file() else None)
    try:
        policy = load_policy(path)
    except PolicyError as exc:
        console.print(f"[red]Invalid permissions file:[/] {exc}")
        raise typer.Exit(code=2) from exc
    if path is not None:
        console.print(f"permissions [cyan]{path}[/] · {policy.extra_rules} extra rule(s)")
    return policy


@app.command()
def version() -> None:
    """Print the runner version."""
    console.print(__version__)


if __name__ == "__main__":
    app()
