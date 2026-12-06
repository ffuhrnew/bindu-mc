"""Kleine Hilfen aus bindu/nomad.py, die provision.py braucht (unverändert übernommen)."""

import threading


class NomadError(Exception):
    """Fehler mit Klartext für die Oberfläche."""


class DeferredWriter:
    """Fasst häufige Schreibwünsche zusammen: höchstens ein Schreibvorgang je `delay` Sekunden."""

    def __init__(self, write, delay=30.0):
        self._write = write
        self._delay = delay
        self._lock = threading.Lock()
        self._timer = None
        self._dirty = False

    def mark(self):
        with self._lock:
            self._dirty = True
            if self._timer is None:
                self._timer = threading.Timer(self._delay, self.flush)
                self._timer.daemon = True
                self._timer.start()

    def flush(self):
        with self._lock:
            dirty, self._dirty = self._dirty, False
            timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()
        if dirty:
            try:
                self._write()
            except Exception:
                pass
