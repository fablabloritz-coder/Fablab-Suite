"""
FabBoard — Sync Worker Background
Polling automatique des sources externes et cache des données
Phase 3 : Système de synchronisation
"""

import threading
import time
import json
from datetime import datetime, timedelta
from models import get_db
import requests
from urllib.parse import quote
import os
from urllib.parse import urlparse


def _normalize_base_url(url):
    if not url:
        return ''
    return str(url).strip().rstrip('/')


def _is_running_in_docker():
    return os.path.exists('/.dockerenv')


def _is_localhost_url(url):
    try:
        host = (urlparse(str(url)).hostname or '').lower()
    except Exception:
        return False
    return host in ('localhost', '127.0.0.1', '::1')


def _default_fabtrack_url():
    from_env = _normalize_base_url(os.environ.get('FABTRACK_URL', ''))
    if from_env:
        return from_env
    if _is_running_in_docker():
        return 'http://host.docker.internal:5555'
    return 'http://localhost:5555'


def normaliser_imprimante(item, source_type=''):
    """Normalise une imprimante Repetier ou PrusaLink pour le widget.

    Repetier expose ``name``/``online``/``active``/``job.progress`` (0-1),
    PrusaLink expose ``printer.state`` et ``job.progress`` (0-100). Le widget
    reçoit toujours ``nom``, ``statut`` (libellé français), ``progress`` (0-100
    ou None) et ``online``/``actif``.
    """
    if not isinstance(item, dict):
        item = {}
    printer = item.get('printer') if isinstance(item.get('printer'), dict) else {}
    job = item.get('job') if isinstance(item.get('job'), dict) else {}

    nom = (
        item.get('nom') or item.get('name') or printer.get('name')
        or item.get('printer_name')
        or ('PrusaLink' if source_type == 'prusalink' else 'Imprimante')
    )
    brut = (
        item.get('statut') or item.get('status') or item.get('state')
        or printer.get('state') or printer.get('status') or ''
    )
    progress_raw = None
    for valeur in (
        item.get('progress'), item.get('progression'),
        job.get('progress'), job.get('completion'),
    ):
        if valeur is not None and valeur != '':
            progress_raw = valeur
            break
    try:
        progress_num = float(progress_raw) if progress_raw is not None else None
    except (TypeError, ValueError):
        progress_num = None
    if progress_num is not None and 0 < progress_num <= 1 and source_type != 'prusalink':
        progress_num *= 100
    progress = None
    if progress_num is not None and progress_num > 0:
        progress = int(round(max(0, min(100, progress_num))))

    texte = str(brut).strip().lower()
    if texte in ('en cours', 'en pause', 'prêt', 'pret', 'hors ligne', 'erreur', 'inconnu'):
        statut = 'Prêt' if texte == 'pret' else (texte[:1].upper() + texte[1:])
    elif any(mot in texte for mot in ('print', 'busy', 'running', 'cours')):
        statut = 'En cours'
    elif 'pause' in texte:
        statut = 'En pause'
    elif any(mot in texte for mot in ('error', 'fail', 'fault', 'erreur')):
        statut = 'Erreur'
    elif any(mot in texte for mot in ('offline', 'disconnect', 'hors')):
        statut = 'Hors ligne'
    elif any(mot in texte for mot in ('idle', 'ready', 'ok', 'operational', 'online', 'prêt', 'pret')):
        statut = 'Prêt'
    elif texte:
        statut = str(brut).strip()
    elif item.get('online') is False or item.get('active') is False:
        statut = 'Hors ligne'
    elif progress is not None:
        statut = 'En cours'
    else:
        statut = 'Inconnu'

    hors_ligne = (
        item.get('online') is False or item.get('active') is False
        or item.get('actif') == 0 or item.get('inactif') is True
        or statut in ('Hors ligne', 'Erreur')
    )
    if statut == 'Hors ligne':
        progress = None
    return {
        'nom': str(nom).strip() or 'Imprimante',
        'statut': statut,
        'progress': progress,
        'online': not hors_ligne,
        'actif': 0 if hors_ligne else 1,
    }


class SyncWorker:
    """Worker qui synchronise les sources externes en continu."""
    
    def __init__(self, poll_interval=10):
        """
        Initialise le worker.
        
        Args:
            poll_interval: Intervalle de polling principal (en secondes)
        """
        self.poll_interval = poll_interval
        self.running = False
        self.thread = None
    
    def start(self):
        """Démarre le worker en background thread."""
        if not self.running:
            self.running = True
            self.thread = threading.Thread(target=self._sync_loop, daemon=True)
            self.thread.start()
            print('[SyncWorker] Sync worker démarré')
    
    def stop(self):
        """Arrête le worker."""
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)
        print('[SyncWorker] Sync worker arrêté')
    
    def _sync_loop(self):
        """Boucle infinie de synchronisation."""
        while self.running:
            try:
                db = get_db()
                try:
                    # Récupérer toutes les sources actives
                    sources = db.execute(
                        'SELECT * FROM sources WHERE actif = 1'
                    ).fetchall()
                    
                    for source_row in sources:
                        # Convertir sqlite3.Row en dict
                        source = dict(source_row)
                        self._sync_source(db, source)
                finally:
                    db.close()
            except Exception as e:
                # Log erreur mais continuer
                print(f'[SyncWorker] Erreur dans boucle: {e}')
            
            # Attendre avant prochain cycle
            time.sleep(self.poll_interval)
    
    def _sync_source(self, db, source):
        """Synchronise une source donnée si nécessaire."""
        source_id = source['id']
        
        # Vérifier si sync est nécessaire
        if not self._should_sync(source):
            return
        
        try:
            # Récupérer les données selon type
            data, error = self._fetch_source_data(source)
            
            if data is not None:
                # Cacher les données
                self._cache_source_data(db, source_id, data, source['sync_interval_sec'])
                
                # Mettre à jour dernière_sync
                db.execute(
                    'UPDATE sources SET derniere_sync = ?, derniere_erreur = ? WHERE id = ?',
                    (datetime.now().isoformat(), '', source_id)
                )
                db.commit()
            else:
                # Enregistrer erreur
                db.execute(
                    'UPDATE sources SET derniere_erreur = ? WHERE id = ?',
                    (error, source_id)
                )
                db.commit()
        except Exception as e:
            print(f'[SyncWorker] Erreur sync source {source_id}: {e}')
            try:
                db.execute(
                    'UPDATE sources SET derniere_erreur = ? WHERE id = ?',
                    (str(e), source_id)
                )
                db.commit()
            except Exception:
                pass
    
    def _should_sync(self, source):
        """Vérifie si une source doit être synchronisée."""
        if not source.get('derniere_sync'):
            return True
        
        try:
            last_sync = datetime.fromisoformat(source['derniere_sync'])
            sync_interval = timedelta(seconds=source.get('sync_interval_sec', 60))
            return datetime.now() >= last_sync + sync_interval
        except (ValueError, TypeError):
            return True
    
    def _fetch_source_data(self, source):
        """
        Récupère les données d'une source.
        
        Returns:
            (data_dict, error_string) ou (None, error_string) en cas d'erreur
        """
        source_type = source['type']
        url = source['url']
        credentials = json.loads(source.get('credentials_json', '{}') or '{}')
        
        try:
            if source_type == 'fabtrack':
                return self._fetch_fabtrack(url, credentials)
            elif source_type in ('repetier', 'prusalink'):
                return self._fetch_printer_api(url, credentials, source_type)
            elif source_type == 'openweathermap':
                return self._fetch_openweathermap(url, credentials)
            elif source_type in ('rss', 'http'):
                return self._fetch_generic_http(url, credentials)
            else:
                return None, f"Type source non supporté: {source_type}"
        except Exception as e:
            return None, str(e)
    
    def _fetch_fabtrack(self, url, credentials):
        """Récupère les stats Fabtrack."""
        url = _normalize_base_url(url)
        candidates = [url]

        fallback = _default_fabtrack_url()
        if _is_localhost_url(url) and fallback and fallback != url:
            candidates.append(fallback)

        last_error = 'Service non disponible'

        for candidate in candidates:
            try:
                # Stats summary (borné à l'année scolaire, repli sur le cumul)
                summary = None
                last_summary_error = None
                for summary_path in ('/api/stats/school-year-summary', '/api/stats/summary'):
                    try:
                        summary_resp = requests.get(f"{candidate}{summary_path}", timeout=4)
                        summary_resp.raise_for_status()
                        summary = summary_resp.json()
                        break
                    except requests.RequestException as exc:
                        last_summary_error = exc
                if summary is None:
                    raise last_summary_error or requests.RequestException('Résumé Fabtrack indisponible')

                # Consommations récentes
                conso_resp = requests.get(f"{candidate}/api/consommations?per_page=10&page=1", timeout=4)
                conso_resp.raise_for_status()
                conso = conso_resp.json()

                # Saisies au-dessus du seuil de leur catégorie (optionnel)
                depassements = []
                try:
                    dep_resp = requests.get(
                        f"{candidate}/api/stats/depassements?jours=7&limit=10", timeout=4)
                    if dep_resp.status_code == 200:
                        depassements = dep_resp.json().get('rows', [])
                except requests.RequestException:
                    pass

                # Reference (machines, etc)
                ref_resp = requests.get(f"{candidate}/api/reference", timeout=4)
                ref_resp.raise_for_status()
                reference = ref_resp.json()

                # Compiler données
                machines = [
                    {
                        'id': m.get('id'),
                        'nom': m.get('nom', 'Machine'),
                        'statut': m.get('statut', 'inconnu'),
                        'actif': m.get('actif', 1),
                    }
                    for m in (reference.get('machines') or [])
                ]

                # Missions
                missions = []
                try:
                    missions_resp = requests.get(f"{candidate}/missions/api/list", timeout=4)
                    if missions_resp.status_code == 200:
                        missions_data = missions_resp.json()
                        missions = missions_data.get('data', [])
                except requests.RequestException:
                    pass  # Missions optionnelles

                return {
                    'summary': summary,
                    'consommations': conso.get('data', []),
                    'machines': machines,
                    'missions': missions,
                    'depassements': depassements,
                    # URL de la source : FabBoard résout les chemins d'images
                    # relatifs renvoyés par Fabtrack (photos d'étape).
                    'source_url': candidate,
                    'fetched_at': datetime.now().isoformat(),
                }, ''
            except requests.RequestException as e:
                last_error = str(e)

        return None, f"Fabtrack: {last_error}"
    
    def _fetch_printer_api(self, url, credentials, source_type):
        """Récupère l'état des imprimantes (Repetier ou PrusaLink)."""
        url = url.rstrip('/')
        
        try:
            if source_type == 'repetier':
                # Repetier Server API
                apikey = credentials.get('apikey', '')
                resp = requests.get(
                    f"{url}/api/v1/printers",
                    headers={'X-Api-Key': apikey} if apikey else {},
                    timeout=4
                )
            else:  # prusalink
                # PrusaLink API
                auth = None
                if credentials.get('user') and credentials.get('pass'):
                    auth = (credentials['user'], credentials['pass'])
                resp = requests.get(
                    f"{url}/api/v1/status",
                    auth=auth,
                    timeout=4
                )
            
            resp.raise_for_status()
            data = resp.json()
            brutes = data.get('printers', []) if source_type == 'repetier' else [data]
            if not isinstance(brutes, list):
                brutes = [brutes]
            printers = [normaliser_imprimante(p, source_type) for p in brutes]
            return {
                'printers': printers,
                'fetched_at': datetime.now().isoformat(),
            }, ''
        except requests.RequestException as e:
            return None, f"{source_type}: {str(e)}"

    def _fetch_openweathermap(self, url, credentials):
        """Récupère les données météo OpenWeatherMap."""
        try:
            apikey = credentials.get('apikey', '')
            city = credentials.get('city', 'Paris')
            
            if not apikey:
                return None, "OpenWeatherMap: API key manquante"
            
            resp = requests.get(
                f"{url}/data/2.5/weather",
                params={'q': city, 'appid': apikey, 'units': 'metric'},
                timeout=4
            )
            resp.raise_for_status()
            
            data = resp.json()
            return {
                'weather': data,
                'fetched_at': datetime.now().isoformat(),
            }, ''
        except requests.RequestException as e:
            return None, f"OpenWeatherMap: {str(e)}"
    
    def _fetch_generic_http(self, url, credentials):
        """Récupère des données JSON d'une API générique."""
        try:
            headers = {}
            if credentials.get('headers'):
                headers = credentials.get('headers')
            
            auth = None
            if credentials.get('user') and credentials.get('pass'):
                auth = (credentials['user'], credentials['pass'])
            
            resp = requests.get(url, auth=auth, headers=headers, timeout=4)
            resp.raise_for_status()
            
            return {
                'data': resp.json(),
                'fetched_at': datetime.now().isoformat(),
            }, ''
        except requests.RequestException as e:
            return None, f"HTTP: {str(e)}"
    
    def _cache_source_data(self, db, source_id, data, interval_sec):
        """Cache les données d'une source."""
        expires_at = datetime.now() + timedelta(seconds=interval_sec)
        data_json = json.dumps(data)
        
        # INSERT OR REPLACE
        db.execute(
            '''INSERT OR REPLACE INTO sources_cache (source_id, data_json, expires_at)
               VALUES (?, ?, ?)''',
            (source_id, data_json, expires_at.isoformat())
        )
        db.commit()


# Instance globale
_worker = None


def start_sync_worker(poll_interval=10):
    """Démarre le worker de synchronisation."""
    global _worker
    if _worker is None:
        _worker = SyncWorker(poll_interval=poll_interval)
        _worker.start()
        return _worker
    return _worker


def stop_sync_worker():
    """Arrête le worker."""
    global _worker
    if _worker:
        _worker.stop()
        _worker = None


def get_sync_worker():
    """Retourne l'instance globale du worker."""
    return _worker
