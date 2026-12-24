"""Captures Playwright de la version stable (serveurs locaux temporaires).

Chaque application est lancée depuis le code courant avec une base temporaire
et des données synthétiques. Aucune donnée réelle n'est lue ni modifiée.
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
SECRET = "capture-secret-key-0123456789abcdef0123456789abcdef"
MOCK_PORT = 3198
ISSUER = f"http://127.0.0.1:{MOCK_PORT}/realms/fabsuite"
UNREACHABLE_ISSUER = "http://127.0.0.1:3197/realms/fabsuite"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


MOCK_MANIFEST = {
    "app": "fabtrack", "name": "FabTrack", "version": "2.33.0",
    "status": "running", "description": "Machines, stock et consommations",
    "icon": "bi-activity", "color": "#F59E0B",
}


class MockOidc(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/fabsuite/manifest":
            payload = MOCK_MANIFEST
        elif self.path == "/realms/fabsuite/.well-known/openid-configuration":
            payload = {
                "issuer": ISSUER,
                "authorization_endpoint": f"{ISSUER}/protocol/openid-connect/auth",
                "token_endpoint": f"{ISSUER}/protocol/openid-connect/token",
                "jwks_uri": f"{ISSUER}/protocol/openid-connect/certs",
                "end_session_endpoint": f"{ISSUER}/protocol/openid-connect/logout",
            }
        else:
            self.send_response(404)
            self.end_headers()
            return
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return None


def wait_http(url: str, name: str, log_path: Path, timeout: float = 45) -> None:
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


def clean_env(extra: dict | None = None) -> dict:
    env = os.environ.copy()
    for key in list(env):
        if key.startswith(("FABSUITE_OIDC_", "ADMIN_PASSWORD", "DB_PATH",
                           "UPLOAD_FOLDER", "FABHOME_", "PORT")):
            env.pop(key, None)
    env.update({
        "PYTHONDONTWRITEBYTECODE": "1",
        "FABSUITE_CHANNEL": "",
        "FLASK_SECRET_KEY": SECRET,
    })
    if extra:
        env.update(extra)
    return env


def start_server(app: str, cwd: Path, tmp: Path, label: str, env_extra: dict | None = None):
    port = free_port()
    data = tmp / f"data-{app}-{label}-{port}"
    log_path = tmp / "logs" / f"{app}-{label}-{port}.log"
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(SERVER), app, str(port), str(data)],
        cwd=str(cwd), env=clean_env(env_extra), stdout=log, stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        wait_http(base + "/admin/login", f"{app} {label}", log_path)
    except Exception:
        proc.kill()
        log.close()
        raise
    return proc, log, base, data


def start_fabhome(cwd: Path, tmp: Path, label: str, apps: list[tuple[str, dict]],
                  env_extra: dict | None = None):
    port = free_port()
    data = tmp / f"data-fabhome-{label}-{port}"
    data.mkdir(parents=True, exist_ok=True)
    env = clean_env({
        "FABHOME_DATA": str(data),
        "FABHOME_DB": str(data / "fabhome.db"),
        "FABHOME_SECRET": SECRET,
        **(env_extra or {}),
    })
    seed = (
        "import json, models\n"
        "models.init_db()\n"
        "apps = json.loads(" + repr(json.dumps(apps, ensure_ascii=False)) + ")\n"
        "for url, payload in apps:\n"
        "    models.create_suite_app(url, payload)\n"
    )
    subprocess.run(
        [sys.executable, "-c", seed],
        cwd=str(cwd), env={**env, "PYTHONPATH": str(cwd)}, check=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    log_path = tmp / "logs" / f"fabhome-{label}-{port}.log"
    log = open(log_path, "w", encoding="utf-8")
    code = (
        "import app as m\n"
        f"m.app.run(host='127.0.0.1', port={port}, debug=False, "
        "use_reloader=False, threaded=True)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code],
        cwd=str(cwd), env={**env, "PYTHONPATH": str(cwd)},
        stdout=log, stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        wait_http(base + "/admin/login", f"fabhome {label}", log_path)
    except Exception:
        proc.kill()
        log.close()
        raise
    return proc, log, base, data


def seed_fabboard(data_dir: Path) -> None:
    """Pose une slide synthétique 2×2 (texte, horloge, compteurs, activités)."""
    db_path = data_dir / "fabboard.db"
    import sqlite3
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    layout = db.execute("SELECT id FROM layouts WHERE code = 'grid_2x2'").fetchone()
    if not layout:
        layout = db.execute("SELECT id FROM layouts ORDER BY id LIMIT 1").fetchone()
    db.execute("DELETE FROM slide_widgets")
    db.execute("DELETE FROM slides")
    slide_id = db.execute(
        "INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif, ecran, planning_json) "
        "VALUES ('Accueil atelier', ?, 0, 60, 1, 1, '{}')",
        (layout["id"],),
    ).lastrowid
    widgets = [
        ("fabtrack_missions", 0, {"max_items": 6, "show_priorities": True}),
        ("activites", 1, {"max_items": 4}),
        ("imprimantes", 2, {}),
        ("horloge", 3, {"style_horloge": "classic", "afficher_date": True}),
    ]
    for code, pos, config in widgets:
        row = db.execute("SELECT id FROM widgets_disponibles WHERE code = ?", (code,)).fetchone()
        if not row:
            continue
        db.execute(
            "INSERT INTO slide_widgets (slide_id, widget_id, position, config_json) "
            "VALUES (?, ?, ?, ?)",
            (slide_id, row["id"], pos, json.dumps(config, ensure_ascii=False)),
        )
    db.commit()
    db.close()


def stop_server(proc, log) -> None:
    try:
        if proc and proc.poll() is None:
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


def hide_modals(page) -> None:
    for _ in range(3):
        page.evaluate(
            """() => {
                for (let i = sessionStorage.length - 1; i >= 0; i--) {
                    const key = sessionStorage.key(i);
                    if (key && key.indexOf('fabsuite:brouillon:') === 0) {
                        sessionStorage.removeItem(key);
                    }
                }
                document.querySelectorAll('.modal.show').forEach(el => {
                    try { bootstrap.Modal.getOrCreateInstance(el).hide(); }
                    catch (e) { el.classList.remove('show'); el.style.display = 'none'; }
                });
                document.querySelectorAll('.modal-backdrop').forEach(el => el.remove());
                document.body.classList.remove('modal-open');
                document.body.style.removeProperty('padding-right');
            }"""
        )
        page.wait_for_timeout(450)


def capture(page, url: str, out: Path, expected: str, absent: str | None = None,
            viewport: tuple[int, int] | None = None) -> None:
    if viewport:
        page.set_viewport_size({"width": viewport[0], "height": viewport[1]})
    body = ""
    for _ in range(10):
        page.goto(url, wait_until="domcontentloaded")
        deadline = time.time() + 4
        while time.time() < deadline:
            page.wait_for_timeout(350)
            body = page.inner_text("body")
            if expected.lower() in body.lower() and (
                absent is None or absent.lower() not in body.lower()
            ):
                break
        if expected.lower() in body.lower() and (
            absent is None or absent.lower() not in body.lower()
        ):
            break
    hide_modals(page)
    page.wait_for_timeout(500)
    body = page.inner_text("body")
    assert expected.lower() in body.lower(), (
        f"{expected!r} absent de {url} : {body[:600]}"
    )
    if absent:
        assert absent.lower() not in body.lower(), (
            f"{absent!r} encore présent sur {url}"
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(out), full_page=True)
    print(f"  {out.relative_to(OUT)} ({out.stat().st_size} octets)")


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="fabsuite-stable-captures-"))
    (tmp / "logs").mkdir()
    mock = ThreadingHTTPServer(("127.0.0.1", MOCK_PORT), MockOidc)
    threading.Thread(target=mock.serve_forever, daemon=True).start()
    print(f"Temporaire : {tmp}")
    running: list[tuple] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900},
                                          locale="fr-FR")
            page = context.new_page()
            page.set_default_timeout(15000)

            fabtrack = start_server("fabtrack", REPO / "Fabtrack", tmp, "ecran")
            running.append(fabtrack)
            pretgo = start_server("pretgo", REPO / "PretGo", tmp, "ecran")
            running.append(pretgo)
            fabboard = start_server(
                "fabboard", REPO / "FabBoard", tmp, "ecran",
                {"FABTRACK_URL": fabtrack[2], "PRETGO_URL": pretgo[2],
                 "PRETGO_API_TOKEN": "capture-token"},
            )
            running.append(fabboard)
            seed_fabboard(fabboard[3])

            tiles = [
                (f"http://127.0.0.1:{MOCK_PORT}/api/fabsuite/manifest", dict(MOCK_MANIFEST)),
                (f"{pretgo[2]}/api/fabsuite/manifest", {
                    "app": "pretgo", "name": "PretGo", "version": "1.40.0",
                    "status": "running", "description": "Prêts et retours du matériel",
                    "icon": "bi-calendar-check", "color": "#F472B6"}),
                (f"{fabboard[2]}/api/fabsuite/manifest", {
                    "app": "fabboard", "name": "FabBoard", "version": "3.43.0",
                    "status": "running", "description": "Écrans TV de l'atelier",
                    "icon": "bi-display", "color": "#A78BFA"}),
                ("http://127.0.0.1:5590/api/fabsuite/manifest", {
                    "app": "fabinventory", "name": "FabInventory", "version": "2.25.0",
                    "status": "running", "description": "Inventaire informatique",
                    "icon": "bi-database", "color": "#34D399"}),
            ]
            fabhome = start_fabhome(REPO / "FabHome", tmp, "launcher", tiles)
            running.append(fabhome)
            print("fabhome — accueil")
            capture(page, fabhome[2] + "/", OUT / "fabhome.png",
                    "FabTrack", "admin / 1234")

            print("fabtrack — accueil")
            capture(page, fabtrack[2] + "/", OUT / "fabtrack.png", "Nouvelle saisie")

            print("pretgo — tableau de bord")
            capture(page, pretgo[2] + "/", OUT / "pretgo.png", "Tableau de bord")

            print("fabboard — écran TV")
            capture(page, fabboard[2] + "/", OUT / "fabboard.png", "Heure actuelle",
                    viewport=(1920, 1080))

            page.set_viewport_size({"width": 1440, "height": 900})
            oidc_env = {
                "FABSUITE_OIDC_ENABLED": "1",
                "FABSUITE_OIDC_ISSUER": ISSUER,
                "FABSUITE_OIDC_CLIENT_ID": "capture-fabinventory",
                "FABSUITE_OIDC_REDIRECT_URL":
                    "https://fabinventory.example.org/oidc/callback",
            }
            inventory = start_server("fabinventory", REPO / "FabInventory" / "FabInventory",
                                     tmp, "sso", oidc_env)
            running.append(inventory)
            print("fabinventory — connexion Keycloak")
            capture(page, inventory[2] + "/admin/login", OUT / "fabinventory.png",
                    "Se connecter avec FabDesk", "Mot de passe actuel")

            fabhome_login = start_fabhome(
                REPO / "FabHome", tmp, "sso", tiles,
                {"FABSUITE_OIDC_ENABLED": "1", "FABSUITE_OIDC_ISSUER": ISSUER,
                 "FABSUITE_OIDC_CLIENT_ID": "capture-fabhome",
                 "FABSUITE_OIDC_REDIRECT_URL":
                     "https://fabhome.example.org/oidc/callback"},
            )
            running.append(fabhome_login)
            print("connexion — Keycloak joignable")
            capture(page, fabhome_login[2] + "/admin/login",
                    OUT / "connexion-keycloak.png",
                    "Se connecter avec FabDesk", "Mot de passe actuel")

            fabhome_secours = start_fabhome(
                REPO / "FabHome", tmp, "secours", tiles,
                {"FABSUITE_OIDC_ENABLED": "1",
                 "FABSUITE_OIDC_ISSUER": UNREACHABLE_ISSUER,
                 "FABSUITE_OIDC_CLIENT_ID": "capture-fabhome",
                 "FABSUITE_OIDC_REDIRECT_URL":
                     "https://fabhome.example.org/oidc/callback"},
            )
            running.append(fabhome_secours)
            print("connexion — Keycloak injoignable (mode secours)")
            capture(page, fabhome_secours[2] + "/admin/login",
                    OUT / "connexion-secours.png", "Mode secours")

            browser.close()
    finally:
        for item in running:
            stop_server(item[0], item[1])
        mock.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print("Captures terminées.")


if __name__ == "__main__":
    main()
