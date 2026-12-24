"""Captures Playwright avant/après du volet 2 (serveurs locaux temporaires)."""
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

TMP = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    r"C:\Users\natah\AppData\Local\Temp\volet2-captures"
)
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(
    r"E:\Fablab-suite\repo\docs\captures\2026-12-24-volet2-beta"
)
TOOLS = Path(__file__).resolve().parent
STUB_PORT = 3199
STUB_URL = f"http://127.0.0.1:{STUB_PORT}"
TOKEN = "capture-token"
SECRET = "capture-secret-key-0123456789abcdef0123456789abcdef"
ADMIN_PASSWORD = "CapturePass2026!"

for sub in ("pretgo", "fabboard", "fabinventory"):
    (OUT / sub).mkdir(parents=True, exist_ok=True)
(TMP / "logs").mkdir(parents=True, exist_ok=True)

app_procs = []


def wait_http(url, name="server", log_path=None, timeout=45):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status < 500:
                    return
        except urllib.error.HTTPError as exc:
            if exc.code < 500:
                return
            last = exc
        except Exception as exc:
            last = exc
        time.sleep(0.3)
    detail = ""
    if log_path and log_path.exists():
        detail = log_path.read_text(encoding="utf-8", errors="replace")[-2500:]
    raise RuntimeError(f"{name} ne répond pas sur {url}: {last}\n{detail}")


def start_app(name, cwd, env_extra, code, port):
    env = os.environ.copy()
    env.update({
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(cwd),
    })
    env.update(env_extra)
    log_path = TMP / "logs" / f"{name}.log"
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-c", code],
        cwd=str(cwd), env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    app_procs.append((name, proc, log, log_path))
    wait_http(f"http://127.0.0.1:{port}/admin/login", name, log_path)
    print(f"  serveur {name} prêt sur {port}")
    return proc


def stop_apps():
    while app_procs:
        name, proc, log, _ = app_procs.pop()
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=10,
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


def login(page, base):
    page.goto(base + "/admin/login", wait_until="domcontentloaded")
    page.fill('input[name="username"]', "admin")
    page.fill('input[name="password"]', ADMIN_PASSWORD)
    with page.expect_navigation(wait_until="domcontentloaded", timeout=15000):
        page.locator('button[type="submit"]').click()
    time.sleep(0.5)
    if "/admin/login" in page.url:
        body = page.inner_text("body")[:800]
        raise RuntimeError(f"Connexion échouée sur {base}: {body}")
    print(f"  login {base} -> {page.url}")


def fermer_modales(page):
    try:
        for _ in range(3):
            if not page.locator(".modal.show").count():
                break
            page.keyboard.press("Escape")
            time.sleep(0.2)
            btn = page.locator(".modal.show .btn-close, .modal.show [data-bs-dismiss='modal']")
            if btn.count():
                try:
                    btn.first.click(timeout=700)
                except Exception:
                    pass
                time.sleep(0.2)
            if page.locator(".modal.show").count():
                page.evaluate("""() => {
                    document.querySelectorAll('.modal.show').forEach(el => {
                        el.classList.remove('show'); el.style.display = 'none';
                        el.setAttribute('aria-hidden', 'true');
                    });
                    document.querySelectorAll('.modal-backdrop').forEach(el => el.remove());
                    document.body.classList.remove('modal-open');
                    document.body.style.overflow = '';
                }""")
                time.sleep(0.2)
    except Exception:
        pass


def goto(page, url, wait_selector=None):
    page.goto(url, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    if wait_selector:
        page.wait_for_selector(wait_selector, timeout=15000)
    time.sleep(0.9)
    fermer_modales(page)
    time.sleep(0.25)


def shot(page, rel, locator=None, full_page=False):
    fermer_modales(page)
    path = OUT / rel
    if locator:
        page.locator(locator).screenshot(path=str(path))
    else:
        page.screenshot(path=str(path), full_page=full_page)
    print(f"  capture {rel} ({path.stat().st_size} octets)")
    if path.stat().st_size < 4000:
        raise RuntimeError(f"Capture trop petite : {path}")


def main():
    stub_log = open(TMP / "logs" / "stub.log", "w", encoding="utf-8")
    stub = subprocess.Popen(
        [sys.executable, str(TOOLS / "stub_server.py"), str(STUB_PORT)],
        cwd=str(TMP), stdout=stub_log, stderr=subprocess.STDOUT,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    wait_http(STUB_URL + "/api/annuaire/humains", "stub", TMP / "logs" / "stub.log")
    print("  stub prêt")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                # ── PretGo avant (beta 53bdcc4) ────────────────────────
                print("PretGo avant")
                start_app(
                    "pretgo-before", TMP / "before" / "PretGo",
                    {"FLASK_SECRET_KEY": SECRET, "FABHOME_URL": STUB_URL,
                     "PRETGO_API_TOKEN": TOKEN},
                    "from app import app; app.run(host='127.0.0.1', port=5101, debug=False)",
                    5101,
                )
                ctx = browser.new_context(viewport={"width": 1280, "height": 950},
                                          locale="fr-FR")
                page = ctx.new_page()
                page.set_default_timeout(15000)
                base = "http://127.0.0.1:5101"
                login(page, base)
                goto(page, base + "/admin/liste-rouge")
                assert "Tapez" in (page.get_attribute("#lr-search", "placeholder") or "")
                page.fill("#lr-search", "Alice")
                page.wait_for_selector(".autocomplete-item", timeout=12000)
                time.sleep(0.3)
                shot(page, "pretgo/pt2-avant-liste-rouge.png")

                goto(page, base + "/admin/champs-personnalises")
                assert "Fiches Personnes" in page.inner_text("body")
                shot(page, "pretgo/pt5-avant-champs.png")
                goto(page, base + "/admin")
                assert "Catégories de personnes" in page.inner_text("body")
                shot(page, "pretgo/pt5-avant-admin.png")
                goto(page, base + "/admin/reglages")
                assert "Catégories personnes" in page.inner_text("body")
                page.locator("#form-reset-partiel").scroll_into_view_if_needed()
                time.sleep(0.3)
                shot(page, "pretgo/pt5-avant-reglages.png")

                goto(page, base + "/correspondance-annuaire")
                page.wait_for_function(
                    "document.querySelector('#corrTotal') && "
                    "document.querySelector('#corrTotal').textContent.trim() !== '—'"
                )
                time.sleep(0.5)
                assert 'data-filtre="actifs_sans_fiche"' not in page.content()
                shot(page, "pretgo/pt8-avant-correspondance.png", full_page=True)
                ctx.close()
                stop_apps()

                # ── PretGo après (code courant) ────────────────────────
                print("PretGo après")
                start_app(
                    "pretgo-after", TMP / "after" / "PretGo",
                    {"FLASK_SECRET_KEY": SECRET, "FABHOME_URL": STUB_URL,
                     "PRETGO_API_TOKEN": TOKEN},
                    "from app import app; app.run(host='127.0.0.1', port=5102, debug=False)",
                    5102,
                )
                ctx = browser.new_context(viewport={"width": 1280, "height": 950},
                                          locale="fr-FR")
                page = ctx.new_page()
                page.set_default_timeout(15000)
                base = "http://127.0.0.1:5102"
                login(page, base)
                goto(page, base + "/admin/liste-rouge")
                texte = page.inner_text("body")
                assert "pretgo.liste_rouge.personne" in texte
                assert "DUPONT Alice" in texte and "Alice Durand" in texte
                assert "Annuaire h-0042" in texte
                shot(page, "pretgo/pt2-apres-liste-rouge.png")
                page.fill("#lr-search", "Alice")
                page.wait_for_selector(".autocomplete-item", timeout=12000)
                time.sleep(0.5)
                shot(page, "pretgo/pt2-apres-recherche-annuaire.png")

                goto(page, base + "/admin/champs-personnalises")
                texte = page.inner_text("body")
                assert "Champs matériel" in texte
                assert "Fiches Personnes" not in texte
                shot(page, "pretgo/pt5-apres-champs.png")
                goto(page, base + "/admin")
                texte = page.inner_text("body")
                assert "Catégories de personnes" not in texte
                shot(page, "pretgo/pt5-apres-admin.png")
                goto(page, base + "/admin/reglages")
                texte = page.inner_text("body")
                assert "Catégories personnes" not in texte
                assert "Champs personnalisés personnes" not in texte
                page.locator("#form-reset-partiel").scroll_into_view_if_needed()
                time.sleep(0.3)
                shot(page, "pretgo/pt5-apres-reglages.png")

                goto(page, base + "/correspondance-annuaire")
                page.wait_for_function(
                    "document.querySelector('#corrTotal') && "
                    "document.querySelector('#corrTotal').textContent.trim() !== '—'"
                )
                time.sleep(0.5)
                assert 'data-filtre="actifs_sans_fiche"' in page.content()
                shot(page, "pretgo/pt8-apres-correspondance.png", full_page=True)
                fermer_modales(page)
                page.click('[data-filtre="actifs_sans_fiche"]')
                page.wait_for_selector("#corrInfoActifsSansFiche:not(.d-none)")
                time.sleep(0.4)
                texte = page.inner_text("body")
                assert "SANS FICHE" in texte
                shot(page, "pretgo/pt8-apres-actifs-sans-fiche.png", full_page=True)
                ctx.close()
                stop_apps()

                # ── FabInventory avant ────────────────────────────────
                print("FabInventory avant")
                start_app(
                    "fabinventory-before", TMP / "before" / "FabInventory" / "FabInventory",
                    {"DB_PATH": str(TMP / "before" / "inv.db"),
                     "UPLOAD_FOLDER": str(TMP / "before" / "uploads"),
                     "SECRET_KEY": SECRET, "ADMIN_PASSWORD": ADMIN_PASSWORD},
                    "from app import app; app.run(host='127.0.0.1', port=5591, debug=False)",
                    5591,
                )
                ctx = browser.new_context(viewport={"width": 1360, "height": 900},
                                          locale="fr-FR")
                page = ctx.new_page()
                page.set_default_timeout(15000)
                base = "http://127.0.0.1:5591"
                login(page, base)
                goto(page, base + "/admin/comptes")
                texte = page.inner_text("body")
                assert "Nouveau compte administrateur" in texte
                shot(page, "fabinventory/fi2-avant-comptes.png")
                goto(page, base + "/admin/demandes")
                texte = page.inner_text("body")
                assert "Ancien Nom FIGE" in texte
                assert "Annuaire :" not in texte
                shot(page, "fabinventory/fi1-avant-demandes.png")
                ctx.close()
                stop_apps()

                # ── FabInventory après ────────────────────────────────
                print("FabInventory après")
                start_app(
                    "fabinventory-after", TMP / "after" / "FabInventory" / "FabInventory",
                    {"DB_PATH": str(TMP / "after" / "inv.db"),
                     "UPLOAD_FOLDER": str(TMP / "after" / "uploads"),
                     "SECRET_KEY": SECRET, "ADMIN_PASSWORD": ADMIN_PASSWORD,
                     "FABHOME_URL": STUB_URL, "PRETGO_API_TOKEN": TOKEN},
                    "from app import app; app.run(host='127.0.0.1', port=5592, debug=False)",
                    5592,
                )
                ctx = browser.new_context(viewport={"width": 1360, "height": 900},
                                          locale="fr-FR")
                page = ctx.new_page()
                page.set_default_timeout(15000)
                base = "http://127.0.0.1:5592"
                login(page, base)
                goto(page, base + "/admin/comptes")
                texte = page.inner_text("body")
                assert "Deux portes pour entrer" in texte
                assert "Compte partagé de la suite" in texte
                assert "Nouveau compte administrateur" not in texte
                shot(page, "fabinventory/fi2-apres-comptes.png")
                goto(page, base + "/admin/demandes")
                texte = page.inner_text("body")
                assert "Ancien Nom FIGE" in texte
                assert "Annuaire : Paul Martin" in texte
                shot(page, "fabinventory/fi1-apres-demandes.png")
                ctx.close()
                stop_apps()

                # ── FabBoard avant ────────────────────────────────────
                print("FabBoard avant")
                start_app(
                    "fabboard-before", TMP / "before" / "FabBoard",
                    {"FABTRACK_URL": STUB_URL},
                    "from app import app; app.run(host='127.0.0.1', port=5581, debug=False)",
                    5581,
                )
                ctx = browser.new_context(viewport={"width": 1400, "height": 900},
                                          locale="fr-FR")
                page = ctx.new_page()
                page.set_default_timeout(20000)
                goto(page, "http://127.0.0.1:5581/")
                page.wait_for_selector(".widget-fabtrack-conso .activite-item", timeout=20000)
                page.wait_for_function(
                    "document.querySelector('.widget-fabtrack-conso') && "
                    "document.querySelector('.widget-fabtrack-conso').textContent.includes('Ancien Nom')"
                )
                time.sleep(0.4)
                shot(page, "fabboard/fb2-avant-widget.png")
                ctx.close()
                stop_apps()

                # ── FabBoard après ────────────────────────────────────
                print("FabBoard après")
                start_app(
                    "fabboard-after", TMP / "after" / "FabBoard",
                    {"FABTRACK_URL": STUB_URL, "FABHOME_URL": STUB_URL,
                     "PRETGO_API_TOKEN": TOKEN},
                    "from app import app; app.run(host='127.0.0.1', port=5582, debug=False)",
                    5582,
                )
                ctx = browser.new_context(viewport={"width": 1400, "height": 900},
                                          locale="fr-FR")
                page = ctx.new_page()
                page.set_default_timeout(20000)
                goto(page, "http://127.0.0.1:5582/")
                page.wait_for_selector(".widget-fabtrack-conso .activite-item", timeout=20000)
                page.wait_for_function(
                    "document.querySelector('.widget-fabtrack-conso') && "
                    "document.querySelector('.widget-fabtrack-conso').textContent.includes('Benjamin HIRTZ')"
                )
                time.sleep(0.4)
                shot(page, "fabboard/fb2-apres-widget.png")
                ctx.close()
                stop_apps()
            finally:
                browser.close()
    finally:
        stop_apps()
        try:
            stub.terminate()
            stub.wait(timeout=5)
        except Exception:
            try:
                stub.kill()
            except Exception:
                pass
        stub_log.close()


if __name__ == "__main__":
    main()
