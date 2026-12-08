"""Announce-Sperre: Identities von Bindu MC senden nur dann Announces, wenn das ausdruecklich erlaubt wurde.

Hintergrund: Mit einer Identity, die zur Verwaltung von Nodes dient, soll nichts im Netz sichtbar werden
(keine LXMF-Adresse, kein Anruf-Ziel, kein NomadNet-Node, keine Antworten auf Pfadanfragen).

Die Sperre sitzt an einer einzigen Stelle, RNS.Destination.announce. Dort laufen ALLE Announces durch:
Chat (LXMF), Anrufe, Propagation, der eigene NomadNet-Node und Antworten auf Pfadanfragen.
Gesperrt sind nur Identities von Bindu MC (die laufende und alle unter identity-files/). Destinations mit
anderen Identities im selben Prozess (z. B. die Transport-Identity im Standalone-Betrieb) bleiben unberuehrt.

Standard: gesperrt. Freigabe pro Identity in <storage>/identity-files/announce-erlaubt.json:
  {"erlaubt": ["<identity-hash>", ...]}
Die Datei wird bei jedem Announce neu gelesen, eine Aenderung wirkt also sofort, ohne Neustart.
"""

import json
import os
import threading

_state = {"dir": None, "running": None, "installed": False, "blocked": 0}
_lock = threading.Lock()


def _file():
    return os.path.join(_state["dir"], "identity-files", "announce-erlaubt.json")


def allowed_set():
    if not _state["dir"]:
        return set()
    try:
        with open(_file(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return {str(h).lower() for h in data.get("erlaubt", [])}
    except (OSError, ValueError, AttributeError):
        return set()


def is_allowed(hexhash):
    return hexhash in allowed_set()


def set_allowed(storage_dir, hexhash, value):
    with _lock:
        path = os.path.join(storage_dir, "identity-files", "announce-erlaubt.json")
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        try:
            with open(path, "r", encoding="utf-8") as f:
                cur = {str(h).lower() for h in json.load(f).get("erlaubt", [])}
        except (OSError, ValueError, AttributeError):
            cur = set()
        (cur.add if value else cur.discard)(hexhash)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"erlaubt": sorted(cur)}, f, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)


def _managed(hexhash):
    if hexhash == _state["running"]:
        return True
    return os.path.exists(os.path.join(_state["dir"], "identity-files", hexhash + ".id"))


def blocked_count():
    return _state["blocked"]


def install(storage_dir, running_identity_hash):
    """Vor dem Start von LXMF und Co. aufrufen (also direkt nach RNS.Reticulum)."""
    import RNS
    _state["dir"] = storage_dir
    _state["running"] = running_identity_hash
    if _state["installed"]:
        return
    original = RNS.Destination.announce

    def guarded(self, *args, **kwargs):
        ident = getattr(self, "identity", None)
        if ident is not None and ident.hash is not None:
            h = ident.hash.hex()
            if _managed(h) and h not in allowed_set():
                _state["blocked"] += 1
                art = "path request answer" if kwargs.get("path_response") else "announce"
                RNS.log("bindu: %s from %s (%s) blocked, identity is not allowed to announce" % (
                    art, RNS.prettyhexrep(self.hash), h[:8]), RNS.LOG_NOTICE)
                return None
        return original(self, *args, **kwargs)

    RNS.Destination.announce = guarded
    _state["installed"] = True
