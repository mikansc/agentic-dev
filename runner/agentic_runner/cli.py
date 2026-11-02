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
from agentic_runner.tools import git

app = typer.Typer(help="Agentic Dev Local Runner — executes agent jobs on this machine.", no_args_is_help=True)
console = Console()


@app.command()
def start(
    token: Annotated[str, typer.Option("--token", "-t", envvar="AGENTIC_RUNNER_TOKEN", help="Project runner token.")],
    server_url: Annotated[
        str, typer.Option("--server-url", "-s", envvar="AGENTIC_SERVER_URL", help="Cloud backend URL (ws/wss/http/https).")
    ] = "ws://localhost:8000",
    repo_path: Annotated[
        Path, typer.Option(
            "--repo",
            "-r",
            help=(
                "Local clone of the project's repository, used only as the origin: card and phase jobs run in"
                " their own git worktrees (under --data-dir) and never change this clone's branch or files."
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
                "Shell template used to run an agent. Placeholders: {prompt} {model} {name} (already shell-quoted)"
                " and {tool_flags}: for agents without write access it blocks the edit tools; for agents with"
                " write access it accepts edits inside the repository, allows a fixed list of local commands"
                " (git, package managers, tests), denies publishing (git push, * publish) and skips Claude Code"
                " user settings. A denied action fails a write agent. Full list in the README."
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
                " worktrees/<project>/deliveries/<delivery>) and the discover worktree of each project."
            ),
            file_okay=False,
        ),
    ] = DEFAULT_DATA_DIR,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """Connect to the control plane (outbound WebSocket only) and execute dispatched jobs."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        handlers=[RichHandler(console=console, show_path=False)],
    )
    repo = repo_path.resolve()
    console.print(f"[bold]agentic-runner[/] {__version__} · repo [cyan]{repo}[/] · name [cyan]{name}[/]")

    def status(text: str) -> None:
        console.log(f"[dim]status:[/] {text}")

    async def emit_logs_locally(client: RunnerClient, message: dict[str, object]) -> None:
        if message.get("type") == "LOG_STREAM" and verbose:
            console.out(str(message.get("chunk", "")), end="")
        await client.send(message)

    def make_executor(client: RunnerClient) -> Executor:
        return Executor(
            repo, lambda m: emit_logs_locally(client, m), agent_command=agent_command, data_dir=data_dir.expanduser().resolve()
        )

    async def prune_worktrees() -> None:
        """FR-040: forget job worktrees deleted from disk while the runner was down."""
        if not await git.is_repo(repo):
            console.print(f"[yellow]⚠ {repo} is not a git repository; card and phase jobs will fail[/]")
            return
        try:
            await git.worktree_prune(repo)
        except git.GitError as exc:
            console.print(f"[yellow]⚠ git worktree prune failed:[/] {exc}")

    async def main() -> None:
        await prune_worktrees()
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        client = RunnerClient(server_url, token, name, make_executor, on_status=status)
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


@app.command()
def version() -> None:
    """Print the runner version."""
    console.print(__version__)


if __name__ == "__main__":
    app()
