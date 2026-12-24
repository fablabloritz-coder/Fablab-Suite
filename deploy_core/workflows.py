import shlex
import sys
from typing import List

from deploy_core.models import DeploymentMode, Operation, StepSpec, WorkflowContext


def _helper_cmd(ctx: WorkflowContext, action: str, app_name: str = "") -> str:
    env_arg = f" --env-file {ctx.env_file}" if ctx.env_file else ""
    app_arg = f" {shlex.quote(app_name)}" if app_name else ""
    helper_call = f"./{shlex.quote(ctx.helper_script)} {action}{app_arg}{env_arg}"

    env_prefix = str((ctx.extras or {}).get("env_prefix", "")).strip()
    if env_prefix:
        helper_call = f"{env_prefix} {helper_call}"

    cmd_parts = [
        f"cd {shlex.quote(ctx.remote_dir)}",
        f"chmod +x ./{shlex.quote(ctx.helper_script)}",
        helper_call,
    ]
    return " && ".join(cmd_parts)


def _local_secret_command() -> str:
    """Écrit FLASK_SECRET_KEY dans .env avant le compose racine local.

    Sans cette clé persistée, FabInventory refuse de démarrer dès qu'un
    nouveau shell ne l'exporte plus.
    """
    return f'"{sys.executable}" scripts/ensure_secret_key.py .env'


def _local_token_command() -> str:
    """Initialise le jeton partagé avant le compose racine local.

    ``sys.executable`` évite de dépendre de ``python3`` (alias Microsoft Store
    sous Windows). Le guillemet double fonctionne avec cmd.exe et POSIX ; le
    script est non bloquant pour qu'une ancienne copie du workspace puisse
    encore démarrer sans jeton, avec un avertissement dans les applications.
    """
    return f'"{sys.executable}" scripts/ensure_pretgo_token.py .env'


def _build_local_workflow(op: Operation, ctx: WorkflowContext) -> List[StepSpec]:
    if op == Operation.INSTALL:
        return [
            StepSpec(
                "local-secret-key",
                "Initialisation de la clé Flask dans .env",
                _local_secret_command(),
                stop_on_failure=False,
            ),
            StepSpec(
                "local-pretgo-token",
                "Initialisation du jeton PretGo",
                _local_token_command(),
                stop_on_failure=False,
            ),
            StepSpec("local-up", "Local compose up (install)", "docker compose up -d --build"),
        ]
    if op == Operation.UPDATE:
        return [
            StepSpec(
                "local-secret-key",
                "Initialisation de la clé Flask dans .env",
                _local_secret_command(),
                stop_on_failure=False,
            ),
            StepSpec(
                "local-pretgo-token",
                "Initialisation du jeton PretGo",
                _local_token_command(),
                stop_on_failure=False,
            ),
            StepSpec("local-up", "Local compose up (update rebuild)", "docker compose up -d --build"),
        ]
    if op == Operation.RESTART:
        return [
            StepSpec("local-restart", "Local compose restart", "docker compose restart"),
        ]
    if op == Operation.AUDIT:
        return [
            StepSpec("local-ps", "Local compose ps", "docker compose ps"),
            StepSpec("local-list", "Docker compose projects", "docker compose ls", stop_on_failure=False),
        ]
    if op == Operation.STATUS:
        return [
            StepSpec("local-status", "Local status", "docker compose ps"),
        ]
    if op == Operation.LOGS:
        return [
            StepSpec("local-logs", "Local logs", "docker compose logs --tail=300"),
        ]
    raise ValueError(f"Unsupported operation for local mode: {op}")


def _build_ssh_workflow(op: Operation, ctx: WorkflowContext) -> List[StepSpec]:
    if op == Operation.INSTALL:
        return [
            StepSpec("repair-env", "Repair env", _helper_cmd(ctx, "repair-env")),
            StepSpec("data-safety", "Data safety precheck", _helper_cmd(ctx, "check-data-safety")),
            StepSpec("install", "Install suite", _helper_cmd(ctx, "install")),
        ]
    if op == Operation.UPDATE:
        return [
            StepSpec("repair-env", "Repair env", _helper_cmd(ctx, "repair-env")),
            StepSpec("data-safety", "Data safety precheck", _helper_cmd(ctx, "check-data-safety")),
            StepSpec("update", "Update suite", _helper_cmd(ctx, "update")),
        ]
    if op == Operation.RESTART:
        return [
            StepSpec("restart", "Relancer la suite", _helper_cmd(ctx, "restart")),
        ]
    if op == Operation.AUDIT:
        return [
            StepSpec("audit", "Audit server", _helper_cmd(ctx, "audit")),
            StepSpec("data-safety", "Data safety post-audit", _helper_cmd(ctx, "check-data-safety"), stop_on_failure=False),
        ]
    if op == Operation.STATUS:
        return [
            StepSpec("status", "Suite status", _helper_cmd(ctx, "status")),
        ]
    if op == Operation.LOGS:
        return [
            StepSpec("logs", "Suite logs", _helper_cmd(ctx, "logs", ctx.logs_app)),
        ]
    raise ValueError(f"Unsupported operation for ssh mode: {op}")


def build_workflow(op: Operation, ctx: WorkflowContext) -> List[StepSpec]:
    if ctx.mode == DeploymentMode.LOCAL:
        return _build_local_workflow(op, ctx)
    if ctx.mode == DeploymentMode.SSH:
        return _build_ssh_workflow(op, ctx)
    raise ValueError(f"Unsupported deployment mode: {ctx.mode}")
