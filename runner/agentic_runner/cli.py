import logging
import socket
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from agentic_runner import __version__, daemon, logging_setup
from agentic_runner.client import RunnerClient
from agentic_runner.config import (
    DEFAULT_SERVER_URL,
    HOME_ENV,
    ConfigError,
    RunnerConfig,
    TokenValidationError,
    config_path,
    default_home,
    load_config,
    save_config,
    validate_server_url,
    validate_token,
)
from agentic_runner.executor import DEFAULT_AGENT_COMMAND, Executor
from agentic_runner.logging_setup import mask_token
from agentic_runner.tools.command_policy import CommandPolicy, PolicyError, load_policy

app = typer.Typer(
    help="Runner local do Agentic Dev: executa os jobs dos agentes nesta máquina.", no_args_is_help=True
)
# soft_wrap: long paths stay on one line, so they can be copied from the terminal.
console = Console(soft_wrap=True)
logger = logging.getLogger(__name__)
PERMISSIONS_FILE = "permissions.toml"
# `status` exit code of a stopped runner, as in LSB init scripts (CA-04).
EXIT_STOPPED = 3

HomeOption = Annotated[
    Path | None,
    typer.Option(
        "--home",
        envvar=HOME_ENV,
        help="Pasta do runner (config.toml, runner.pid, state.json, runner.log e worktrees). Padrão: ~/.agentic-runner.",
        file_okay=False,
    ),
]

CONNECTION_LABELS = {
    "connecting": "conectando",
    "online": "online",
    "reconnecting": "reconectando",
    "auth_failed": "token recusado",
    "outdated": "runner desatualizado",
    "stopped": "parado",
}


def _home(home: Path | None) -> Path:
    return (home or default_home()).expanduser().resolve()


def _load(home: Path) -> RunnerConfig | None:
    try:
        return load_config(home)
    except ConfigError as exc:
        console.print(f"[red]Configuração inválida:[/] {exc}")
        raise typer.Exit(code=1) from exc


def _need_setup(home: Path) -> None:
    console.print(
        f"Nenhuma configuração encontrada em [cyan]{config_path(home)}[/]."
        " Rode [bold]agentic-runner setup[/] para configurar o runner."
    )


@app.command()
def setup(home: HomeOption = None) -> None:
    """Configura o runner: URL do servidor, token de runner, pasta raiz e nome da máquina."""
    home = _home(home)
    try:
        current = load_config(home)
    except ConfigError as exc:
        console.print(f"[yellow]A configuração atual não pôde ser lida e será substituída:[/] {exc}")
        current = None
    if current is not None:
        console.print(f"Configuração atual em [cyan]{config_path(home)}[/]:")
        console.print(f"  Servidor: {current.server_url}")
        console.print(f"  Token: {mask_token(current.token)}")
        console.print(f"  Pasta raiz: {current.root_dir}")
        console.print(f"  Nome da máquina: {current.name}")
        console.print("Pressione Enter para manter cada valor.")

    server_url = _ask_server_url(current.server_url if current else DEFAULT_SERVER_URL)
    token = _ask_token(current.token if current else None)
    root_dir = _ask_root(current.root_dir if current else Path.cwd())
    name = typer.prompt("Nome da máquina", default=current.name if current else socket.gethostname()).strip()

    console.print("Validando o token…")
    try:
        who = validate_token(server_url, token)
    except TokenValidationError as exc:
        console.print(f"[red]Não foi possível validar o token:[/] {exc}")
        console.print("Nada foi gravado.")
        raise typer.Exit(code=1) from exc
    path = save_config(home, RunnerConfig(server_url, token, root_dir, name))
    prefix = f"{who.token_prefix}…" if who.token_prefix else mask_token(token)
    console.print(
        f"[green]Configuração gravada[/] em [cyan]{path}[/] (permissão 600). Token {prefix} de [bold]{who.github_login}[/]."
    )
    _offer_start(home)


def _ask_server_url(default: str) -> str:
    while True:
        try:
            return validate_server_url(typer.prompt("URL do servidor", default=default))
        except ValueError as exc:
            console.print(f"[red]URL inválida:[/] {exc}")


def _ask_token(current: str | None) -> str:
    if current is not None:
        typed: str = typer.prompt(
            f"Token de runner (Enter mantém {mask_token(current)})", default="", show_default=False, hide_input=True
        )
        return typed.strip() or current
    while True:
        typed = typer.prompt("Token de runner (escopo runner)", default="", show_default=False, hide_input=True)
        if typed.strip():
            return typed.strip()
        console.print("[red]Informe o token de runner, gerado na tela de tokens do Agentic Dev.[/]")


def _ask_root(default: Path) -> Path:
    while True:
        raw: str = typer.prompt("Pasta raiz com os clones dos projetos", default=str(default))
        path = Path(raw.strip()).expanduser().resolve()
        if path.is_dir():
            return path
        console.print(f"[red]A pasta {path} não existe.[/] Informe uma pasta existente.")


def _confirm(question: str) -> bool:
    """Yes/no in Portuguese (`typer.confirm` only takes y/n); Enter means yes."""
    while True:
        answer: str = typer.prompt(f"{question} [S/n]", default="", show_default=False)
        answer = answer.strip().lower()
        if answer in ("", "s", "sim", "y", "yes"):
            return True
        if answer in ("n", "não", "nao", "no"):
            return False
        console.print("Responda s (sim) ou n (não).")


def _offer_start(home: Path) -> None:
    if not daemon.SUPPORTED:
        return
    pid = daemon.running_pid(home)
    if pid is None:
        if _confirm("Iniciar o runner agora?"):
            _start(home, verbose=False)
        return
    if not _confirm(f"O runner está rodando (PID {pid}). Reiniciar agora para usar a nova configuração?"):
        console.print("A nova configuração vale a partir do próximo início do runner.")
        return
    if not daemon.terminate(home, pid):
        console.print(f"[red]O runner (PID {pid}) não parou a tempo;[/] tente de novo em instantes.")
        raise typer.Exit(code=1)
    _start(home, verbose=False)


@app.command()
def start(
    home: HomeOption = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Log detalhado (nível DEBUG).")] = False,
) -> None:
    """Inicia o runner em segundo plano com a configuração do `setup`."""
    home = _home(home)
    if not daemon.SUPPORTED:
        console.print("O runner em segundo plano não é suportado no Windows.")
        raise typer.Exit(code=1)
    if _load(home) is None:
        _need_setup(home)
        raise typer.Exit(code=1)
    pid = daemon.running_pid(home)
    if pid is not None:
        console.print(f"O runner já está rodando (PID {pid}). Logs em [cyan]{daemon.log_path(home)}[/]")
        return
    _start(home, verbose=verbose)


def _start(home: Path, *, verbose: bool) -> None:
    try:
        pid = daemon.spawn(home, verbose=verbose)
    except daemon.DaemonError as exc:
        console.print(f"[red]Não foi possível iniciar o runner:[/] {exc}")
        _print_errors(home)
        raise typer.Exit(code=1) from exc
    console.print(f"Runner iniciado (PID {pid}). Logs em [cyan]{daemon.log_path(home)}[/]")


@app.command()
def status(home: HomeOption = None) -> None:
    """Mostra se o runner está rodando, a conexão, a pasta raiz, os jobs ativos e o log. Parado: código 3."""
    home = _home(home)
    if not daemon.SUPPORTED:
        console.print("O runner em segundo plano não é suportado no Windows.")
        raise typer.Exit(code=1)
    current = _load(home)
    found = daemon.daemon_status(home)
    if not found.running:
        if current is None:
            _need_setup(home)
        else:
            console.print("Runner: [red]parado[/]")
            console.print(f"Log: [cyan]{daemon.log_path(home)}[/]")
            _print_errors(home)
        raise typer.Exit(code=EXIT_STOPPED)
    state = found.state or {}
    connection = str(state.get("connection") or "connecting")
    console.print(f"Runner: [green]rodando[/] (PID {found.pid})")
    console.print(f"Conexão: {CONNECTION_LABELS.get(connection, connection)}")
    console.print(f"Último heartbeat: {state.get('last_heartbeat') or 'nenhum ainda'}")
    console.print(f"Pasta raiz: {state.get('root_dir') or (current.root_dir if current else '?')}")
    console.print(f"Jobs ativos: {state.get('active_jobs', 0)} de {state.get('max_parallel', 1)}")
    if state.get("started_at"):
        console.print(f"Iniciado em: {state['started_at']} (versão {state.get('version', '?')})")
    if current is not None:
        console.print(f"Servidor: {current.server_url} · token {mask_token(current.token)}")
    console.print(f"Log: [cyan]{daemon.log_path(home)}[/]")


def _print_errors(home: Path) -> None:
    lines = daemon.last_error_lines(home)
    if lines:
        console.print("Últimas linhas de erro do log:")
        for line in lines:
            console.print(f"  {line}", markup=False, highlight=False)


@app.command(hidden=True)
def run(
    home: HomeOption = None,
    agent_command: Annotated[
        str,
        typer.Option(
            "--agent-command",
            envvar="AGENTIC_AGENT_COMMAND",
            help=(
                "Shell template used to run an agent. Placeholders: {prompt} {model} {name} (already shell-quoted)"
                " {model_flags} and {tool_flags}. See the README."
            ),
        ),
    ] = DEFAULT_AGENT_COMMAND,
    data_dir: Annotated[
        Path | None,
        typer.Option(
            "--data-dir",
            envvar="AGENTIC_RUNNER_DATA_DIR",
            help="Where the job and discover worktrees live. Default: the runner home.",
            file_okay=False,
        ),
    ] = None,
    permissions_file: Annotated[
        Path | None,
        typer.Option(
            "--permissions-file",
            envvar="AGENTIC_RUNNER_PERMISSIONS",
            help="TOML that adds command prefixes to the agents' permissions. Default: <data-dir>/permissions.toml.",
            dir_okay=False,
        ),
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """Internal: the daemon process launched by `start`. Reads the token from config.toml (D7)."""
    home = _home(home)
    config = load_config(home)
    if config is None:
        console.print(f"Nenhuma configuração em {config_path(home)}: rode `agentic-runner setup`.")
        raise typer.Exit(code=1)
    log_file = logging_setup.configure(home, config.token, verbose=verbose)
    data = (data_dir or home).expanduser().resolve()
    policy = _load_policy(permissions_file, data)
    root = config.root_dir.expanduser().resolve()
    logger.info("Log: %s · data dir %s", log_file, data)

    def make_executor(client: RunnerClient) -> Executor:
        return Executor(client.root_dir, client.send, agent_command=agent_command, data_dir=data, policy=policy)

    code = daemon.serve(home, RunnerConfig(config.server_url, config.token, root, config.name), make_executor)
    raise typer.Exit(code=code)


def _load_policy(permissions_file: Path | None, data_dir: Path) -> CommandPolicy:
    """The agents' command policy: the given file, else `<data-dir>/permissions.toml` if it exists (ADR-0020)."""
    default = data_dir / PERMISSIONS_FILE
    path = permissions_file.expanduser() if permissions_file else (default if default.is_file() else None)
    try:
        policy = load_policy(path)
    except PolicyError as exc:
        logger.error("Invalid permissions file: %s", exc)
        raise typer.Exit(code=2) from exc
    if path is not None:
        logger.info("Permissions %s · %d extra rule(s)", path, policy.extra_rules)
    return policy


@app.command()
def version() -> None:
    """Mostra a versão do runner."""
    console.print(__version__)


if __name__ == "__main__":
    app()
