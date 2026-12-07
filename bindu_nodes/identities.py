"""Identitaeten-Verwaltung: mehrere Reticulum-Identitaeten halten, importieren, wechseln.

MeshChat bindet genau EINE Identity beim Start (LXMF-Router, Datenbank, Anrufe). Ein Wechsel heisst also:
die gewaehlte Identity als <storage>/identity ablegen und den Prozess neu starten. Jede Identity behaelt ihre
eigenen Daten unter <storage>/identities/<hash>/ (Chats, Datenbank).

Schluessel gehen nie verloren: Jede bekannte Identity liegt als Kopie in <storage>/identity-files/<hash>.id,
Entfernen verschiebt nur in identity-files/entfernt/. Ein Export ueber das Web gibt es bewusst nicht
(die Oberflaeche hat keine Anmeldung); die Dateien lassen sich per SSH kopieren.
"""

import atexit
import base64
import json
import os
import re
import shutil
import sys
import threading
import time

from . import stumm

HASH_RE = re.compile(r"^[0-9a-f]{32}$")
KEY_LEN = 64  # RNS-Identity: 32 Byte X25519 + 32 Byte Ed25519 (privat)


class IdentityError(Exception):
    pass


def _admin_file(storage_dir):
    return os.path.join(storage_dir, "identity-files", "verwaltung.json")


def admin_hash(storage_dir):
    """Hash der Identity, mit der sich Bindu gegenueber Nodes ausweist (None = die laufende Identity)."""
    try:
        with open(_admin_file(storage_dir), "r", encoding="utf-8") as f:
            h = str(json.load(f).get("hash", "")).lower()
        return h if HASH_RE.match(h) else None
    except (OSError, ValueError, AttributeError):
        return None


def admin_identity(chat):
    """Die Verwaltungs-Identity als RNS.Identity. Sie wird nur zum Ausweisen auf Links gebraucht,
    sendet nichts und haelt keine Destination. Fehlt sie, gilt die laufende Identity."""
    import RNS
    h = admin_hash(chat.storage_dir)
    if h:
        path = os.path.join(chat.storage_dir, "identity-files", h + ".id")
        try:
            ident = RNS.Identity.from_file(path)
            if ident is not None:
                return ident
        except Exception:
            pass
    return chat.identity


class IdentityStore:
    def __init__(self, chat):
        import RNS
        self.RNS = RNS
        self.chat = chat
        self.storage_dir = chat.storage_dir
        self.active_file = os.path.join(self.storage_dir, "identity")
        self.files_dir = os.path.join(self.storage_dir, "identity-files")
        self.trash_dir = os.path.join(self.files_dir, "entfernt")
        self.names_file = os.path.join(self.files_dir, "namen.json")
        os.makedirs(self.files_dir, mode=0o700, exist_ok=True)
        self._lock = threading.Lock()
        self._register_current()

    # -- Hilfen ------------------------------------------------------------------------------------------------
    def _load(self, key: bytes):
        if len(key) != KEY_LEN:
            raise IdentityError("Keine gueltige Identity: erwartet werden genau %d Byte (Datei oder Base64)." % KEY_LEN)
        identity = self.RNS.Identity(create_keys=False)
        if not identity.load_private_key(key):
            raise IdentityError("Identity konnte nicht geladen werden.")
        return identity

    def _path(self, hexhash):
        return os.path.join(self.files_dir, hexhash + ".id")

    def _names(self):
        try:
            with open(self.names_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_names(self, names):
        tmp = self.names_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(names, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.names_file)

    def _write_key(self, path, key: bytes):
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key)
        os.replace(tmp, path)

    def _register_current(self):
        """Die laufende Identity immer als Kopie sichern, sonst waere sie nach einem Wechsel nur noch im Datenordner."""
        current = self.chat.identity
        path = self._path(current.hash.hex())
        if not os.path.exists(path):
            self._write_key(path, current.get_private_key())
            names = self._names()
            names.setdefault(current.hash.hex(), "")
            self._save_names(names)

    def _active_hash_on_disk(self):
        try:
            with open(self.active_file, "rb") as f:
                return self._load(f.read()).hash.hex()
        except (OSError, IdentityError):
            return None

    def _lxmf_address(self, identity):
        return self.RNS.Destination.hash(identity, "lxmf", "delivery").hex()

    # -- Oeffentliche Funktionen --------------------------------------------------------------------------------
    def listing(self):
        running = self.chat.identity.hash.hex()
        names = self._names()
        items = []
        for entry in sorted(os.listdir(self.files_dir)):
            if not entry.endswith(".id"):
                continue
            hexhash = entry[:-3]
            if not HASH_RE.match(hexhash):
                continue
            try:
                with open(self._path(hexhash), "rb") as f:
                    identity = self._load(f.read())
            except (OSError, IdentityError):
                continue
            items.append({
                "hash": hexhash,
                "name": names.get(hexhash, ""),
                "lxmf_address": self._lxmf_address(identity),
                "active": hexhash == running,
                "has_data": os.path.isdir(os.path.join(self.storage_dir, "identities", hexhash)),
                "announce_erlaubt": stumm.is_allowed(hexhash),
                "verwaltung": hexhash == (admin_hash(self.storage_dir) or running),
            })
        items.sort(key=lambda i: (not i["active"], i["name"].lower(), i["hash"]))
        # Wechsel ist nur moeglich, wenn die Identity aus <storage>/identity kommt (nicht per Startparameter erzwungen)
        on_disk = self._active_hash_on_disk()
        return {"identities": items, "running": running, "can_switch": on_disk == running,
                "pending": on_disk if on_disk and on_disk != running else None}

    def set_admin(self, hexhash):
        if not os.path.exists(self._path(hexhash)):
            raise IdentityError("Identity unbekannt.")
        path = _admin_file(self.storage_dir)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"hash": hexhash}, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)

    def set_announce(self, hexhash, value):
        if not os.path.exists(self._path(hexhash)):
            raise IdentityError("Identity unbekannt.")
        stumm.set_allowed(self.storage_dir, hexhash, bool(value))

    def add(self, key: bytes, name: str):
        identity = self._load(key)
        hexhash = identity.hash.hex()
        with self._lock:
            path = self._path(hexhash)
            if os.path.exists(path):
                raise IdentityError("Diese Identity ist schon vorhanden (%s)." % hexhash)
            self._write_key(path, key)
            names = self._names()
            names[hexhash] = (name or "").strip()[:60]
            self._save_names(names)
        return hexhash

    def add_base64(self, text: str, name: str):
        try:
            key = base64.b64decode("".join(text.split()), validate=True)
        except Exception:
            raise IdentityError("Das ist kein gueltiges Base64.")
        return self.add(key, name)

    def generate(self, name: str):
        identity = self.RNS.Identity(create_keys=True)
        return self.add(identity.get_private_key(), name)

    def rename(self, hexhash, name):
        if not os.path.exists(self._path(hexhash)):
            raise IdentityError("Unbekannte Identity.")
        with self._lock:
            names = self._names()
            names[hexhash] = (name or "").strip()[:60]
            self._save_names(names)

    def remove(self, hexhash):
        if hexhash == self.chat.identity.hash.hex():
            raise IdentityError("Die laufende Identity kann nicht entfernt werden. Erst eine andere waehlen.")
        path = self._path(hexhash)
        if not os.path.exists(path):
            raise IdentityError("Unbekannte Identity.")
        with self._lock:
            os.makedirs(self.trash_dir, mode=0o700, exist_ok=True)
            shutil.move(path, os.path.join(self.trash_dir, "%s-%d.id" % (hexhash, int(time.time()))))
            names = self._names()
            names.pop(hexhash, None)
            self._save_names(names)

    def activate(self, hexhash):
        """Legt die Identity als Startidentity ab. Der Neustart folgt getrennt (restart_soon)."""
        if self._active_hash_on_disk() != self.chat.identity.hash.hex():
            raise IdentityError("Die Identity wurde per Startparameter vorgegeben. Ein Wechsel ist hier nicht moeglich.")
        path = self._path(hexhash)
        if not os.path.exists(path):
            raise IdentityError("Unbekannte Identity.")
        with open(path, "rb") as f:
            key = f.read()
        self._load(key)  # nochmal pruefen, bevor die Startdatei ueberschrieben wird
        self._register_current()
        with self._lock:
            self._write_key(self.active_file, key)


def restart_soon(delay=1.0):
    """Startet den Prozess an Ort und Stelle neu (gleiche PID, Dienst und Electron merken nichts).
    Vorher laufen die atexit-Handler, damit RNS und LXMF ihre Zustaende speichern."""
    def go():
        time.sleep(delay)
        try:
            atexit._run_exitfuncs()
        except Exception:
            pass
        argv = [sys.executable] + (sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv)
        os.execv(sys.executable, argv)

    threading.Thread(target=go, daemon=True).start()
