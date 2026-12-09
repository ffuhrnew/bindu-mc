"""Plugin-Host: laedt Erweiterungen aus Ordnern und haengt sie an MeshChat.

Ein Plugin ist ein Ordner:

    plugins/<name>/
        manifest.json   Name, Version, Seitenleisten-Eintraege, optional "critical": true
        plugin.py       def register(ctx)  - haengt Routen, Dienste und Filter ein
        frontend/       Quellen der Oberflaeche (nur zum Bauen)
        dist/           fertig gebaute Oberflaeche (frontend.js, frontend.css), wird ausgeliefert

Gesucht wird in <Programmordner>/plugins (mitgeliefert) und <Datenordner>/plugins (selbst installiert);
bei gleichem Namen gewinnt der Datenordner. <Datenordner>/plugins/plugins.json kann Plugins abschalten:
    {"disabled": ["nomadhost"]}     oder      {"enabled": []}  (nackter Kern, nur Genanntes wird geladen)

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
        self.dirty = False  # Einstellungen geaendert, Neustart noetig

    # -- Suche ------------------------------------------------------------------------------------------------
    def _config_path(self):
        return os.path.join(self.config_dir, "plugins.json") if self.config_dir else None

    def _config(self):
        path = self._config_path()
        if not path:
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _is_enabled(self, name, cfg):
        """plugins.json: {"enabled": [...]} = nur diese laden; sonst alle ausser {"disabled": [...]}."""
        if isinstance(cfg.get("enabled"), list):
            return name in {str(n) for n in cfg["enabled"]}
        return name not in {str(n) for n in cfg.get("disabled", [])}

    def _save_enabled(self, names):
        path = self._config_path()
        if not path:
            raise PluginError("no data directory")
        os.makedirs(self.config_dir, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"enabled": sorted(names)}, f, indent=2)
        os.replace(tmp, path)
        self.dirty = True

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
        cfg = self._config()
        found = self.discover()
        order = sorted(found, key=lambda n: (found[n][1].get("order", 100), n))
        for name in order:
            folder, manifest = found[name]
            if not self._is_enabled(name, cfg):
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
    def _all_names(self):
        names = set(self.status)
        names.update(self.discover())
        return names

    def set_enabled(self, name, flag):
        if name not in self._all_names():
            raise PluginError("unknown plugin")
        cfg = self._config()
        current = {n for n in self._all_names() if self._is_enabled(n, cfg)}
        if flag:
            current.add(name)
        else:
            current.discard(name)
        self._save_enabled(current)

    def install_zip(self, data):
        """Entpackt ein Plugin-ZIP (manifest.json im Wurzelordner oder in genau einem Unterordner)
        nach <Datenordner>/plugins/<name>. Das Plugin ist danach AUS, bis es eingeschaltet wird."""
        import io, shutil, tempfile, zipfile
        if not self.config_dir:
            raise PluginError("no data directory")
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise PluginError("not a zip file")
        infos = zf.infolist()
        if len(infos) > 2000 or sum(i.file_size for i in infos) > 64 * 1024 * 1024:
            raise PluginError("zip too large")
        for i in infos:
            parts = i.filename.replace("\\", "/").split("/")
            if i.filename.startswith("/") or ".." in parts or ((i.external_attr >> 16) & 0o170000) == 0o120000:
                raise PluginError("unsafe path in zip: %s" % i.filename)
        names = [i.filename for i in infos]
        if "manifest.json" in names:
            prefix = ""
        else:
            tops = {n.split("/")[0] for n in names if n.strip("/")}
            prefix = (next(iter(tops)) + "/") if len(tops) == 1 and (next(iter(tops)) + "/manifest.json") in names else None
        if prefix is None:
            raise PluginError("manifest.json not found in zip")
        try:
            manifest = json.loads(zf.read(prefix + "manifest.json").decode("utf-8"))
            name = str(manifest.get("name", ""))
        except Exception:
            raise PluginError("manifest.json unusable")
        if not NAME_RE.match(name):
            raise PluginError("invalid plugin name")
        if manifest.get("python") and (prefix + str(manifest["python"])) not in names:
            raise PluginError("plugin file %s missing" % manifest["python"])
        target = os.path.join(self.config_dir, name)
        tmp = tempfile.mkdtemp(prefix=".install-", dir=self._ensure_dir())
        try:
            for i in infos:
                if not i.filename.startswith(prefix) or i.is_dir():
                    continue
                rel = i.filename[len(prefix):]
                dest = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with zf.open(i) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
            if os.path.isdir(target):
                shutil.rmtree(target)
            os.replace(tmp, target)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        # neues Plugin: nur in der Liste, nicht eingeschaltet
        cfg = self._config()
        self._save_enabled({n for n in self._all_names() if n != name and self._is_enabled(n, cfg)})
        return name

    def _ensure_dir(self):
        os.makedirs(self.config_dir, exist_ok=True)
        return self.config_dir

    def remove(self, name):
        import shutil
        found = self.discover().get(name)
        if not found or os.path.dirname(os.path.abspath(found[0])) != os.path.abspath(self.config_dir or ""):
            raise PluginError("only plugins from the data folder can be removed")
        shutil.rmtree(found[0])
        cfg = self._config()
        self._save_enabled({n for n in self._all_names() if n != name and self._is_enabled(n, cfg)})

    def listing(self):
        out = []
        entries = dict(self.status)
        for name, (folder, manifest) in self.discover().items():  # frisch installierte, noch nicht geladene
            if name not in entries or entries[name]["dir"] != folder:
                entries[name] = {"status": "disabled", "manifest": manifest, "dir": folder}
        for name, st in sorted(entries.items()):
            m = st["manifest"]
            dist = os.path.join(st["dir"], "dist")
            entry = {
                "name": name, "title": m.get("title", name), "version": m.get("version", ""),
                "description": m.get("description", ""), "critical": bool(m.get("critical")),
                "source": "user" if self.config_dir and os.path.dirname(os.path.abspath(st["dir"])) == os.path.abspath(self.config_dir) else "bundled",
                "enabled": st["status"] != "disabled",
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
            return web.json_response({
                "plugins": host.listing(), "pending_restart": host.dirty,
                "can_restart": bool(os.environ.get("INVOCATION_ID")),  # laeuft unter systemd, wird neu gestartet
            })

        @self.routes.post("/api/v1/plugins/{name}/enabled")
        async def plugin_enabled(request):
            try:
                body = await request.json()
                host.set_enabled(request.match_info["name"], bool(body.get("enabled")))
            except PluginError as exc:
                return web.json_response({"error": str(exc)}, status=400)
            return web.json_response({"ok": True, "pending_restart": host.dirty})

        @self.routes.post("/api/v1/plugins/install")
        async def plugin_install(request):
            reader = await request.multipart()
            field = await reader.next()
            if field is None or field.name != "file":
                return web.json_response({"error": "file missing"}, status=400)
            data = bytearray()
            while True:
                chunk = await field.read_chunk()
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > 32 * 1024 * 1024:
                    return web.json_response({"error": "file too large"}, status=400)
            try:
                name = host.install_zip(bytes(data))
            except PluginError as exc:
                return web.json_response({"error": str(exc)}, status=400)
            return web.json_response({"ok": True, "name": name, "pending_restart": host.dirty})

        @self.routes.delete("/api/v1/plugins/{name}")
        async def plugin_remove(request):
            try:
                host.remove(request.match_info["name"])
            except PluginError as exc:
                return web.json_response({"error": str(exc)}, status=400)
            return web.json_response({"ok": True, "pending_restart": host.dirty})

        @self.routes.post("/api/v1/plugins/restart")
        async def plugin_restart(request):
            if not os.environ.get("INVOCATION_ID"):
                return web.json_response({"error": "not running under systemd; restart manually"}, status=400)
            import asyncio
            asyncio.get_event_loop().call_later(0.5, lambda: os._exit(3))  # on-failure: systemd startet neu
            return web.json_response({"ok": True})
