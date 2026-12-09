"""Plugin-Host: laedt Erweiterungen aus Ordnern und haengt sie an MeshChat.

Ein Plugin ist ein Ordner:

    plugins/<name>/
        manifest.json   Name, Version, Seitenleisten-Eintraege, optional "critical": true
        plugin.py       def register(ctx)  - haengt Routen, Dienste und Filter ein
        frontend/       Quellen der Oberflaeche (nur zum Bauen)
        dist/           fertig gebaute Oberflaeche (frontend.js, frontend.css), wird ausgeliefert

Gesucht wird in <Programmordner>/plugins (mitgeliefert) und <Datenordner>/plugins (selbst installiert);
bei gleichem Namen gewinnt der Datenordner. <Datenordner>/plugins/plugins.json kann Plugins abschalten:
    {"disabled": ["nomadhost"]}

Der Kern kennt drei Einhaengepunkte:
  1. Backend laden:     PluginHost.load()  -> plugin.register(ctx)
  2. Announce-Filter:   ctx.add_announce_filter(fn)  und  PluginHost.allow_announce()
  3. Oberflaeche:       GET /api/v1/plugins (Manifeste) und /plugins/<name>/... (dist-Ordner)
"""

import importlib.util
import json
import logging
import os
import re
import sys

from aiohttp import web

log = logging.getLogger("bindu.plugins")

NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


class PluginError(Exception):
    pass


class PluginContext:
    """Das, was ein Plugin von MeshChat sieht."""

    def __init__(self, host, name, folder, manifest):
        self._host = host
        self.name = name
        self.dir = folder
        self.manifest = manifest
        self.chat = host.chat
        self.routes = host.routes
        self.log = logging.getLogger("bindu.plugin." + name)

    @property
    def storage_dir(self):
        return self.chat.storage_dir

    @property
    def identity(self):
        return self.chat.identity

    def provide(self, service, obj):
        """Anderen Plugins etwas anbieten (zum Beispiel eine Funktion). Abfrage erst bei Gebrauch."""
        self._host.services[service] = obj

    def service(self, service, default=None):
        return self._host.services.get(service, default)

    def add_announce_filter(self, fn):
        """fn(identity_hex, destination_or_None, path_response) -> False sperrt den Announce."""
        self._host.announce_filters.append((self.name, fn))

    def on_ready(self, fn):
        """fn() laeuft, sobald MeshChat fertig initialisiert ist, kurz vor dem Start des Webservers."""
        self._host.ready_callbacks.append((self.name, fn))


class PluginHost:
    def __init__(self, chat, routes, roots, config_dir=None):
        self.chat = chat
        self.routes = routes if routes is not None else web.RouteTableDef()
        self.roots = [r for r in roots if r]
        self.config_dir = config_dir
        self.services = {}
        self.announce_filters = []
        self.ready_callbacks = []
        self.status = {}  # name -> {"status": ok|disabled|error, "error": ..., "manifest": {...}, "dir": ...}
        self._loaded = False
        self._guard_installed = False

    # -- Suche ------------------------------------------------------------------------------------------------
    def _disabled(self):
        if not self.config_dir:
            return set()
        try:
            with open(os.path.join(self.config_dir, "plugins.json"), "r", encoding="utf-8") as f:
                return {str(n) for n in json.load(f).get("disabled", [])}
        except (OSError, ValueError, AttributeError):
            return set()

    def discover(self):
        found = {}
        for root in self.roots:
            try:
                entries = sorted(os.listdir(root))
            except OSError:
                continue
            for entry in entries:
                folder = os.path.join(root, entry)
                mf = os.path.join(folder, "manifest.json")
                if not os.path.isfile(mf):
                    continue
                try:
                    with open(mf, "r", encoding="utf-8") as f:
                        manifest = json.load(f)
                    name = str(manifest.get("name", entry))
                    if not NAME_RE.match(name):
                        raise PluginError("invalid plugin name %r" % name)
                except Exception as exc:
                    log.warning("Plugin %s: manifest unusable: %s", entry, exc)
                    continue
                found[name] = (folder, manifest)  # spaeter Wurzel ueberschreibt frueher
        return found

    # -- Laden ------------------------------------------------------------------------------------------------
    def load(self):
        if self._loaded:
            return
        self._loaded = True
        disabled = self._disabled()
        found = self.discover()
        order = sorted(found, key=lambda n: (found[n][1].get("order", 100), n))
        for name in order:
            folder, manifest = found[name]
            if name in disabled:
                self.status[name] = {"status": "disabled", "manifest": manifest, "dir": folder}
                continue
            try:
                self._load_one(name, folder, manifest)
                self.status[name] = {"status": "ok", "manifest": manifest, "dir": folder}
            except Exception as exc:
                log.error("Plugin %s failed to load: %s", name, exc, exc_info=True)
                self.status[name] = {"status": "error", "error": str(exc), "manifest": manifest, "dir": folder}
                if manifest.get("critical"):
                    # Kritische Plugins (zum Beispiel die Announce-Sperre) duerfen nicht still fehlen.
                    raise PluginError("critical plugin %r failed to load: %s" % (name, exc))
        self._register_routes()

    def _load_one(self, name, folder, manifest):
        entry = manifest.get("python")
        if entry:
            modname = "bindu_plugin_" + name.replace("-", "_")
            spec = importlib.util.spec_from_file_location(
                modname, os.path.join(folder, entry), submodule_search_locations=[folder])
            if spec is None or spec.loader is None:
                raise PluginError("cannot load %s" % entry)
            module = importlib.util.module_from_spec(spec)
            sys.modules[modname] = module
            try:
                spec.loader.exec_module(module)
                module.register(PluginContext(self, name, folder, manifest))
            except Exception:
                sys.modules.pop(modname, None)
                raise
        dist = os.path.join(folder, "dist")
        if os.path.isdir(dist):
            self.routes.static("/plugins/%s/" % name, dist)

    def ready(self):
        for name, fn in self.ready_callbacks:
            try:
                fn()
            except Exception as exc:
                log.warning("Plugin %s: start failed: %s", name, exc)

    # -- Announce-Filter --------------------------------------------------------------------------------------
    def allow_announce(self, identity_hex, destination=None, path_response=False):
        for name, fn in self.announce_filters:
            try:
                if fn(identity_hex, destination, path_response) is False:
                    return False
            except Exception as exc:
                log.error("Announce filter of plugin %s failed, announce blocked: %s", name, exc)
                return False
        return True

    def install_announce_guard(self):
        """Jeden Announce (auch Antworten auf Pfadanfragen) durch die Filter schicken."""
        import RNS
        if self._guard_installed or getattr(RNS.Destination.announce, "_bindu_guard", False):
            return
        original = RNS.Destination.announce
        host = self

        def guarded(dest, *args, **kwargs):
            ident = getattr(dest, "identity", None)
            if ident is not None and getattr(ident, "hash", None) is not None:
                path_response = kwargs.get("path_response", args[1] if len(args) > 1 else False)
                if not host.allow_announce(ident.hash.hex(), dest, bool(path_response)):
                    return None
            return original(dest, *args, **kwargs)

        guarded._bindu_guard = True
        RNS.Destination.announce = guarded
        self._guard_installed = True

    # -- Oberflaeche ------------------------------------------------------------------------------------------
    def listing(self):
        out = []
        for name, st in sorted(self.status.items()):
            m = st["manifest"]
            dist = os.path.join(st["dir"], "dist")
            entry = {
                "name": name, "title": m.get("title", name), "version": m.get("version", ""),
                "status": st["status"], "error": st.get("error"),
                "nav": m.get("nav", []) if st["status"] == "ok" else [],
                "frontend": None, "css": None,
            }
            if st["status"] == "ok":
                if os.path.isfile(os.path.join(dist, "frontend.js")):
                    entry["frontend"] = "frontend.js"
                    entry["build"] = int(os.path.getmtime(os.path.join(dist, "frontend.js")))  # gegen alten Browser-Cache
                if os.path.isfile(os.path.join(dist, "frontend.css")):
                    entry["css"] = "frontend.css"
            out.append(entry)
        return out

    def _register_routes(self):
        host = self

        @self.routes.get("/api/v1/plugins")
        async def plugins(request):
            return web.json_response({"plugins": host.listing()})
