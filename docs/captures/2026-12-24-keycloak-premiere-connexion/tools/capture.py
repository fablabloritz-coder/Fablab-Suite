"""Captures Playwright avant/après — connexion Keycloak et secours local.

Serveurs locaux temporaires et données 100 % synthétiques. « Avant » : archive
git de la bêta 72fea8c. « Après » : copie du dossier de travail courant.
Aucune donnée réelle n'est lue ni modifiée.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parents[1]
SERVER = REPO / "tests" / "e2e" / "server.py"
APPS = {
    "fabhome": ("FabHome", "FabHome"),
    "fabtrack": ("Fabtrack", "Fabtrack"),
    "pretgo": ("PretGo", "PretGo"),
    "fabboard": ("FabBoard", "FabBoard"),
    "fabinventory": ("FabInventory/FabInventory", "FabInventory/FabInventory"),
}
MOCK_PORT = 3198
ISSUER = f"http://127.0.0.1:{MOCK_PORT}/realms/fabsuite"
UNREACHABLE_ISSUER = "http://127.0.0.1:3197/realms/fabsuite"
SECRET = "capture-secret-key-0123456789abcdef0123456789abcdef"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class MockOidc(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/realms/fabsuite/.well-known/openid-configuration":
            self.send_response(404)
            self.end_headers()
            return
        corps = json.dumps({
            "issuer": ISSUER,
            "authorization_endpoint": f"{ISSUER}/protocol/openid-connect/auth",
            "token_endpoint": f"{ISSUER}/protocol/openid-connect/token",
            "jwks_uri": f"{ISSUER}/protocol/openid-connect/certs",
            "end_session_endpoint": f"{ISSUER}/protocol/openid-connect/logout",
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):
        return None


def copy_app(source: Path, target: Path) -> None:
    shutil.copytree(
        source,
        target,
        ignore=shutil.ignore_patterns(
            "data", "docker-data", ".venv", "venv", "__pycache__",
            "*.pyc", "tests", ".git",
        ),
    )


def prepare_workdirs(tmp: Path) -> tuple[Path, Path]:
    before = tmp / "before"
    after = tmp / "after"
    before.mkdir()
    after.mkdir()
    archive = subprocess.run(
        ["git", "archive", "72fea8c", "FabHome", "Fabtrack", "PretGo",
         "FabBoard", "FabInventory/FabInventory"],
        cwd=str(REPO), capture_output=True, check=True,
    )
    subprocess.run(["tar", "-x", "-C", str(before)], input=archive.stdout, check=True)
    for folder, _ in APPS.values():
        copy_app(REPO / folder, after / folder)
    return before, after


def wait_http(url: str, name: str, log_path: Path, timeout: float = 45):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status < 500:
                    return
        except urllib.error.HTTPError as exc:
            if exc.code < 500:
                return
            last = exc
        except Exception as exc:
            last = exc
        time.sleep(0.3)
    detail = log_path.read_text(encoding="utf-8", errors="replace")[-2500:]
    raise RuntimeError(f"{name} ne répond pas sur {url}: {last}\n{detail}")


def start_server(app: str, cwd: Path, tmp: Path, mode: str):
    port = free_port()
    data = tmp / f"data-{app}-{mode}-{port}"
    env = os.environ.copy()
    for key in list(env):
        if key.startswith("FABSUITE_OIDC_"):
            env.pop(key, None)
    env.update({
        "PYTHONDONTWRITEBYTECODE": "1",
        "FABSUITE_CHANNEL": "",
    })
    if mode in ("sso", "secours"):
        env.update({
            "FABSUITE_OIDC_ENABLED": "1",
            "FABSUITE_OIDC_ISSUER": ISSUER if mode == "sso" else UNREACHABLE_ISSUER,
            "FABSUITE_OIDC_CLIENT_ID": f"capture-{app}",
            "FABSUITE_OIDC_REDIRECT_URL": f"http://127.0.0.1:{port}/oidc/callback",
        })
    else:
        env["FABSUITE_OIDC_ENABLED"] = "0"
    log_path = tmp / "logs" / f"{app}-{mode}-{port}.log"
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(SERVER), app, str(port), str(data)],
        cwd=str(cwd), env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    wait_http(base + "/admin/login", f"{app} {mode}", log_path)
    return proc, log, base


def stop_server(proc, log):
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            )
        else:
            proc.terminate()
            proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        log.close()
    except Exception:
        pass


def capture(page, url: str, out: Path, expected: str, absent: str | None = None):
    last = ""
    for _ in range(20):
        page.goto(url, wait_until="domcontentloaded")
        last = page.inner_text("body")
        if expected.lower() in last.lower() and (
            absent is None or absent.lower() not in last.lower()
        ):
            break
        time.sleep(0.3)
    page.wait_for_load_state("networkidle")
    body = page.inner_text("body")
    assert expected.lower() in body.lower(), (
        f"{expected!r} absent de {url} : {body[:500]}"
    )
    if absent:
        assert absent.lower() not in body.lower(), (
            f"{absent!r} encore présent sur {url}"
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(out), full_page=True)
    print(f"  {out.relative_to(OUT)} ({out.stat().st_size} octets)")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="keycloak-captures-"))
    (tmp / "logs").mkdir()
    before, after = prepare_workdirs(tmp)
    mock = ThreadingHTTPServer(("127.0.0.1", MOCK_PORT), MockOidc)
    threading.Thread(target=mock.serve_forever, daemon=True).start()
    print(f"Temporaire : {tmp}")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, locale="fr-FR"
            )
            page = context.new_page()
            page.set_default_timeout(15000)

            for app, (folder, _) in APPS.items():
                dossier = OUT / app
                print(f"{app} — avant (72fea8c, mode local historique)")
                proc, log, base = start_server(app, before / folder, tmp, "avant")
                try:
                    capture(
                        page, base + "/admin/login",
                        dossier / "avant-local.png",
                        "Mot de passe",
                    )
                finally:
                    stop_server(proc, log)

                print(f"{app} — après, Keycloak non configuré")
                proc, log, base = start_server(app, after / folder, tmp, "local")
                try:
                    capture(
                        page, base + "/admin/login",
                        dossier / "apres-local.png",
                        "Keycloak non configuré",
                    )
                finally:
                    stop_server(proc, log)

                print(f"{app} — après, Keycloak joignable (formulaire local masqué)")
                proc, log, base = start_server(app, after / folder, tmp, "sso")
                try:
                    capture(
                        page, base + "/admin/login",
                        dossier / "apres-sso.png",
                        "Se connecter avec FabDesk",
                        "Mot de passe actuel",
                    )
                finally:
                    stop_server(proc, log)

                print(f"{app} — après, Keycloak injoignable (mode secours)")
                proc, log, base = start_server(app, after / folder, tmp, "secours")
                try:
                    capture(
                        page, base + "/admin/login",
                        dossier / "apres-secours.png",
                        "Mode secours",
                    )
                finally:
                    stop_server(proc, log)

            browser.close()
    finally:
        mock.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print("Captures terminées.")


if __name__ == "__main__":
    main()
