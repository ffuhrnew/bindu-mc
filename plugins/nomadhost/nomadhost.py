"""NomadNet-Node hosten: Seiten (Micron, .mu) und Dateien ueber Reticulum ausliefern, verwalten und announcen.

Ein NomadNet-Node ist eine Destination ``nomadnetwork.node`` mit Request-Handlern fuer ``/page/<datei>`` und
``/file/<datei>``. Hier haengt der Node an der Identity, mit der Bindu MC laeuft; jede Identity hat damit ihre
eigene Node-Adresse und ihren eigenen Ordner:

    <storage>/identities/<hash>/nomadnode/
        config.json   Name, an/aus, Announce-Intervall
        pages/        *.mu  (index.mu ist die Startseite)
        files/        beliebige Dateien zum Herunterladen

Es werden nur statische Seiten ausgeliefert. Skripte werden nie ausgefuehrt (anders als bei NomadNet selbst).
Dateinamen sind flach und streng begrenzt, es gibt keine Unterordner und keine Pfad-Tricks.
"""

import json
import os
import re
import threading
import time
from collections import deque

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
MIN_INTERVAL_MIN = 10  # LoRa: nicht oefter als alle 10 Minuten
MAX_PAGE_BYTES = 256 * 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_NAME_LEN = 64

DEFAULT_INDEX = """>Willkommen

Dies ist ein Node von `!Bindu MC`!.

Seiten bearbeitest du in Bindu MC unter `!Mein Node`!.
"""


class NomadHostError(Exception):
    pass


class NomadHost:
    def __init__(self, chat, announce_allowed=None):
        import RNS
        self.RNS = RNS
        self.chat = chat
        self._allowed = announce_allowed or (lambda identity_hex: True)  # vom Plugin 'identities' geliefert
        self.identity = chat.identity
        self.identity_hash = self.identity.hash.hex()
        self.base = os.path.join(chat.storage_dir, "identities", self.identity_hash, "nomadnode")
        self.pages_dir = os.path.join(self.base, "pages")
        self.files_dir = os.path.join(self.base, "files")
        self.config_file = os.path.join(self.base, "config.json")
        self._lock = threading.RLock()
        self._destination = None
        self._registered = set()
        self._stop = threading.Event()
        self._thread = None
        self._wake = threading.Event()
        self.last_announce = None
        self.announce_count = 0
        self.requests_served = 0
        self.recent = deque(maxlen=30)
        os.makedirs(self.pages_dir, mode=0o700, exist_ok=True)
        os.makedirs(self.files_dir, mode=0o700, exist_ok=True)
        self.cfg = self._load_config()
        if not any(n.endswith(".mu") for n in os.listdir(self.pages_dir)):
            self._write(os.path.join(self.pages_dir, "index.mu"), DEFAULT_INDEX.encode("utf-8"))

    # -- Konfiguration -----------------------------------------------------------------------------------------
    def _load_config(self):
        cfg = {"enabled": False, "name": "Bindu MC Node", "interval_min": 0}
        try:
            with open(self.config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update({k: data[k] for k in cfg if k in data})
        except (OSError, ValueError):
            pass
        return cfg

    def _save_config(self):
        self._write(self.config_file, json.dumps(self.cfg, indent=2).encode("utf-8"))

    @staticmethod
    def _write(path, data):
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)

    def configure(self, enabled=None, name=None, interval_min=None):
        with self._lock:
            if name is not None:
                name = str(name).strip()
                if not name or len(name) > MAX_NAME_LEN:
                    raise NomadHostError("The node name must be 1 to %d characters." % MAX_NAME_LEN)
                self.cfg["name"] = name
            if interval_min is not None:
                try:
                    interval_min = int(interval_min)
                except (TypeError, ValueError):
                    raise NomadHostError("The interval must be a number of minutes (0 = manual only).")
                if interval_min != 0 and not (MIN_INTERVAL_MIN <= interval_min <= 7 * 24 * 60):
                    raise NomadHostError("Interval: 0 (manual only) or %d to 10080 minutes." % MIN_INTERVAL_MIN)
                self.cfg["interval_min"] = interval_min
            was = self.cfg["enabled"]
            if enabled is not None:
                self.cfg["enabled"] = bool(enabled)
            self._save_config()
            if self.cfg["enabled"]:
                self._start()
                if not was:
                    try:
                        self.announce()
                    except NomadHostError:
                        pass  # gesperrte Identity: Status zeigt den Grund, Seiten werden trotzdem vorbereitet
                else:
                    self._wake.set()  # neues Intervall uebernehmen
            else:
                self._stop_node()

    # -- Namen -------------------------------------------------------------------------------------------------
    @staticmethod
    def check_name(name, mu=False):
        name = (name or "").strip()
        if mu and not name.endswith(".mu"):
            name += ".mu"
        if not NAME_RE.match(name) or ".." in name:
            raise NomadHostError("Invalid name (allowed: letters, digits, . _ -; max. 64 characters, no path).")
        return name

    # -- Seiten ------------------------------------------------------------------------------------------------
    def _listing(self, folder, suffix=None):
        out = []
        for n in sorted(os.listdir(folder)):
            p = os.path.join(folder, n)
            if n.endswith(".tmp") or not os.path.isfile(p) or (suffix and not n.endswith(suffix)):
                continue
            st = os.stat(p)
            out.append({"name": n, "size": st.st_size, "mtime": int(st.st_mtime)})
        return out

    def read_page(self, name):
        name = self.check_name(name, mu=True)
        try:
            with open(os.path.join(self.pages_dir, name), "rb") as f:
                return f.read().decode("utf-8", errors="replace")
        except FileNotFoundError:
            raise NomadHostError("Page not found.")

    def write_page(self, name, content):
        name = self.check_name(name, mu=True)
        data = (content or "").encode("utf-8")
        if len(data) > MAX_PAGE_BYTES:
            raise NomadHostError("Page too large (max. %d KB)." % (MAX_PAGE_BYTES // 1024))
        with self._lock:
            self._write(os.path.join(self.pages_dir, name), data)
            self._sync()
        return name

    def delete_page(self, name):
        name = self.check_name(name, mu=True)
        with self._lock:
            try:
                os.remove(os.path.join(self.pages_dir, name))
            except FileNotFoundError:
                raise NomadHostError("Page not found.")
            self._sync()

    # -- Dateien -----------------------------------------------------------------------------------------------
    def write_file(self, name, data):
        name = self.check_name(name)
        if len(data) > MAX_FILE_BYTES:
            raise NomadHostError("File too large (max. %d MB)." % (MAX_FILE_BYTES // 1024 // 1024))
        with self._lock:
            self._write(os.path.join(self.files_dir, name), data)
            self._sync()
        return name

    def delete_file(self, name):
        name = self.check_name(name)
        with self._lock:
            try:
                os.remove(os.path.join(self.files_dir, name))
            except FileNotFoundError:
                raise NomadHostError("File not found.")
            self._sync()

    # -- Reticulum ---------------------------------------------------------------------------------------------
    def _ensure_destination(self):
        RNS = self.RNS
        if self._destination is None:
            self._destination = RNS.Destination(
                self.identity, RNS.Destination.IN, RNS.Destination.SINGLE, "nomadnetwork", "node")
        return self._destination

    def _sync(self):
        """Request-Handler passend zu den Dateien auf der Platte (neu) anmelden."""
        if self._destination is None:
            return
        RNS = self.RNS
        want = set()
        for p in self._listing(self.pages_dir, ".mu"):
            want.add("/page/" + p["name"])
        for p in self._listing(self.files_dir):
            want.add("/file/" + p["name"])
        for path in list(self._registered - want):
            self._destination.deregister_request_handler(path)
            self._registered.discard(path)
        for path in want - self._registered:
            self._destination.register_request_handler(
                path, response_generator=self._serve, allow=RNS.Destination.ALLOW_ALL)
            self._registered.add(path)

    def _serve(self, path, data, request_id, link_id, remote_identity, requested_at):
        """Antwort auf eine Seiten-/Dateianfrage. Der Pfad wird erneut streng geprueft."""
        try:
            kind, _, name = path.partition("/")[2].partition("/")
            name = self.check_name(name)
            if kind == "page":
                folder = self.pages_dir
            elif kind == "file":
                folder = self.files_dir
            else:
                return None
            full = os.path.join(folder, name)
            if not os.path.isfile(full):
                return None
            self.requests_served += 1
            self.recent.appendleft({
                "t": time.time(), "path": path,
                "from": remote_identity.hash.hex() if remote_identity is not None else None,
            })
            if kind == "page":
                with open(full, "rb") as f:
                    return f.read()
            return [open(full, "rb"), {"name": name.encode("utf-8")}]
        except Exception as exc:  # nie die Reticulum-Schleife stoeren
            self.RNS.log("bindu/nomadhost: Anfrage %s fehlgeschlagen: %s" % (path, exc), self.RNS.LOG_ERROR)
            return None

    def _start(self):
        with self._lock:
            self._ensure_destination()
            self._sync()
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(target=self._loop, name="bindu-nomadhost", daemon=True)
                self._thread.start()

    def _stop_node(self):
        """Node abschalten: Handler abmelden (keine Antworten mehr), kein Announce mehr."""
        with self._lock:
            self._stop.set()
            self._wake.set()
            if self._destination is not None:
                for path in list(self._registered):
                    self._destination.deregister_request_handler(path)
                self._registered.clear()

    def _loop(self):
        while not self._stop.is_set():
            minutes = self.cfg.get("interval_min", 0)
            self._wake.wait(timeout=(minutes * 60) if minutes else 3600)
            if self._stop.is_set():
                return
            if self._wake.is_set():
                self._wake.clear()
                continue  # nur Intervall neu lesen
            if minutes:
                try:
                    self.announce()
                except Exception as exc:
                    self.RNS.log("bindu/nomadhost: Announce fehlgeschlagen: %s" % exc, self.RNS.LOG_ERROR)

    def announce(self):
        if not self.cfg["enabled"]:
            raise NomadHostError("The node is switched off.")
        if not self._allowed(self.identity_hash):
            raise NomadHostError("This identity is not allowed to announce. Allow it under Identities (Allow announces) "
                                 "or use a different identity for the node.")
        with self._lock:
            self._ensure_destination().announce(app_data=self.cfg["name"].encode("utf-8"))
            self.last_announce = time.time()
            self.announce_count += 1

    def autostart(self):
        if self.cfg["enabled"]:
            self._start()
            try:
                self.announce()
            except NomadHostError:
                pass

    # -- Status ------------------------------------------------------------------------------------------------
    def status(self):
        with self._lock:
            dest = self._destination
            return {
                "enabled": self.cfg["enabled"],
                "running": bool(self._registered) or (dest is not None and not self._stop.is_set()),
                "name": self.cfg["name"],
                "interval_min": self.cfg["interval_min"],
                "min_interval_min": MIN_INTERVAL_MIN,
                "identity_hash": self.identity_hash,
                "destination_hash": dest.hash.hex() if dest is not None else self._expected_hash(),
                "pages": self._listing(self.pages_dir, ".mu"),
                "files": self._listing(self.files_dir),
                "announce_erlaubt": bool(self._allowed(self.identity_hash)),
                "last_announce": self.last_announce,
                "announce_count": self.announce_count,
                "requests_served": self.requests_served,
                "recent_requests": list(self.recent),
                "folder": self.base,
            }

    def _expected_hash(self):
        RNS = self.RNS
        try:
            name_hash = RNS.Destination.hash_from_name_and_identity("nomadnetwork.node", self.identity)
            return name_hash.hex()
        except Exception:
            return None
