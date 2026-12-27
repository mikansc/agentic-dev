import logging
import socket
import sys
import time
from pathlib import Path
from typing import Annotated, Any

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
    """Mostra se o runner está rodando, a conexão, as desconexões, a pasta raiz, os jobs ativos e o log. Parado: código 3."""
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
    disconnects = state.get("disconnects", 0)
    last = state.get("last_disconnect")
    if isinstance(last, dict) and last:
        details: list[str] = []
        if last.get("at"):
            details.append(f"em {last['at']}")
        if last.get("close_code") is not None:
            close = str(last["close_code"])
            if last.get("close_reason"):
                close += f" {last['close_reason']}"
            details.append(f"código {close}")
        if last.get("reason"):
            details.append(f"motivo {last['reason']}")
        jobs = last.get("active_jobs")
        if isinstance(jobs, list) and jobs:
            details.append(f"jobs {', '.join(str(job) for job in jobs)}")
        suffix = f" (última {' · '.join(details)})" if details else ""
        console.print(f"Desconexões: {disconnects}{suffix}", markup=False, highlight=False)
    else:
        console.print(f"Desconexões: {disconnects}")
    console.print(f"Pasta raiz: {state.get('root_dir') or (current.root_dir if current else '?')}")
    console.print(f"Jobs ativos: {state.get('active_jobs', 0)} de {state.get('max_parallel', 1)}")
    if state.get("started_at"):
        console.print(f"Iniciado em: {state['started_at']} (versão {state.get('version', '?')})")
    if current is not None:
        console.print(f"Servidor: {current.server_url} · token {mask_token(current.token)}")
    console.print(f"Log: [cyan]{daemon.log_path(home)}[/]")


@app.command()
def stop(
    home: HomeOption = None,
    wait: Annotated[
        bool, typer.Option("--wait", help="Espera os jobs em andamento terminarem; nenhum job novo vem para esta máquina.")
    ] = False,
    cancel: Annotated[
        bool, typer.Option("--cancel", help="Cancela agora os jobs em andamento (padrão sem terminal interativo).")
    ] = False,
    force: Annotated[
        bool,
        typer.Option("--force", help="Encerra à força (SIGKILL) o runner e os agentes, quando ele não para sozinho."),
    ] = False,
) -> None:
    """Para o runner. Com jobs em andamento, pergunta se espera terminarem ou cancela agora."""
    home = _home(home)
    if not daemon.SUPPORTED:
        console.print("O runner em segundo plano não é suportado no Windows.")
        raise typer.Exit(code=1)
    if wait and cancel:
        console.print("[red]Use --wait ou --cancel, não os dois.[/]")
        raise typer.Exit(code=2)
    found = daemon.daemon_status(home)
    if not found.running or found.pid is None:
        daemon.remove_pid_file(home)
        console.print("O runner não está rodando.")
        return
    pid = found.pid
    if force:
        _force_stop(home, pid)
        return
    jobs = _running_jobs(found.state)
    if jobs:
        console.print(f"O runner (PID {pid}) tem {len(jobs)} job(s) em andamento:")
        for job in jobs:
            since = f" · desde {job['started_at']}" if job.get("started_at") else ""
            console.print(f"  • {job.get('label') or job.get('job_id')}{since}", markup=False, highlight=False)
        cancel = cancel or (not wait and _choose_cancel())
    # Without running jobs (and without --cancel) the daemon drains too: a job dispatched right now is not lost.
    if not daemon.signal_stop(pid, cancel=cancel):
        _stopped(home, "O runner já tinha parado.")
        return
    if cancel:
        if jobs:
            console.print("Cancelando os jobs e parando o runner…")
    else:
        if jobs:
            console.print("Nenhum job novo vem para esta máquina. Aguardando os jobs em andamento terminarem…")
        _wait_for_jobs(home, pid)
    if not daemon.wait_stopped(home):
        console.print(
            f"[red]O runner (PID {pid}) não parou em {daemon.STOP_TIMEOUT_SECONDS:.0f} s.[/]"
            f" Veja o log em [cyan]{daemon.log_path(home)}[/]. Para encerrá-lo à força, junto com os agentes,"
            " rode [bold]agentic-runner stop --force[/]."
        )
        _print_errors(home)
        raise typer.Exit(code=1)
    _stopped(home, f"Runner parado{' e jobs cancelados' if cancel and jobs else ''}.")


def _running_jobs(state: dict[str, Any] | None) -> list[dict[str, Any]]:
    jobs = (state or {}).get("jobs")
    return [job for job in jobs if isinstance(job, dict)] if isinstance(jobs, list) else []


def _interactive() -> bool:
    return sys.stdin.isatty()


def _choose_cancel() -> bool:
    """Esperar ou cancelar (D9); without a terminal to ask, cancels."""
    if not _interactive():
        console.print("Sem terminal interativo: os jobs serão cancelados (use --wait para esperar).")
        return True
    while True:
        answer: str = typer.prompt("Esperar os jobs terminarem (e) ou cancelar agora (c)?", default="", show_default=False)
        answer = answer.strip().lower()
        if answer in ("e", "esperar", "w", "wait"):
            return False
        if answer in ("c", "cancelar", "cancel"):
            return True
        console.print("Responda e (esperar) ou c (cancelar).")


def _wait_for_jobs(home: Path, pid: int) -> None:
    """Follows the drain in state.json until the daemon's jobs end; Ctrl+C leaves it draining on its own."""
    shown: int | None = None
    try:
        while daemon.running_pid(home) == pid:
            jobs = _running_jobs(daemon.daemon_status(home).state)
            if not jobs:
                return
            if len(jobs) != shown:
                shown = len(jobs)
                console.print(f"  {shown} job(s) em andamento…")
            time.sleep(daemon.POLL_SECONDS * 5)
    except KeyboardInterrupt:
        console.print("\nO runner continua sem receber jobs novos e para sozinho quando os jobs terminarem.")
        raise typer.Exit(code=1) from None


def _force_stop(home: Path, pid: int) -> None:
    daemon.force_kill(pid)
    if not daemon.wait_stopped(home, timeout=5):
        console.print(f"[red]Não foi possível encerrar o runner (PID {pid}).[/]")
        raise typer.Exit(code=1)
    _stopped(home, "Runner encerrado à força. Os jobs em andamento aparecem como runner desconectado.")


def _stopped(home: Path, message: str) -> None:
    daemon.remove_pid_file(home)
    console.print(message)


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
                " {model_flags}, {tool_flags}, {session_flags} and {system_prompt_flags}. See the README."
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
