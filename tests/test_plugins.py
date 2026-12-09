"""Plugin-Host und die mitgelieferten Plugins, ohne Funk und ohne laufendes Reticulum.

Start:  python tests/test_plugins.py   (braucht rns, aiohttp)
"""
import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import RNS
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from bindu_plugins.host import PluginError, PluginHost

ROOT = os.path.join(os.path.dirname(__file__), "..", "plugins")


class FakeChat:
    def __init__(self, storage):
        self.storage_dir = storage
        self.storage_path = os.path.join(storage, "identities", "x")
        os.makedirs(self.storage_path, exist_ok=True)
        self.identity = RNS.Identity()


def check(cond, text):
    print(("OK   " if cond else "FAIL ") + text)
    if not cond:
        check.failed += 1


check.failed = 0


async def main():
    tmp = tempfile.mkdtemp()
    chat = FakeChat(tmp)
    host = PluginHost(chat, None, [ROOT, os.path.join(tmp, "plugins")], config_dir=os.path.join(tmp, "plugins"))
    host.load()
    st = {n: v["status"] for n, v in host.status.items()}
    check(st == {"identities": "ok", "nodes": "ok", "nomadhost": "ok"}, "three plugins loaded: %s" % st)
    check(host.services.get("announce_allowed") and host.services.get("admin_identity"), "services provided")

    # Announce-Sperre ueber den Host
    running = chat.identity.hash.hex()
    check(host.allow_announce(running) is False, "running identity blocked by default")
    other = RNS.Identity().hash.hex()
    check(host.allow_announce(other) is True, "unmanaged identity untouched")
    host.services["announce_allowed"]  # exists
    from bindu_plugin_identities import stumm
    stumm.set_allowed(tmp, running, True)
    check(host.allow_announce(running) is True, "allowed after release")
    stumm.set_allowed(tmp, running, False)
    check(host.allow_announce(running) is False, "blocked again")

    # Fehlerhafter Filter sperrt (fail closed)
    host.announce_filters.append(("broken", lambda *a: 1 / 0))
    check(host.allow_announce(other) is False, "failing filter blocks")
    host.announce_filters.pop()

    # Web: Manifeste und Routen
    app = web.Application()
    app.add_routes(host.routes)
    async with TestClient(TestServer(app)) as client:
        r = await client.get("/api/v1/plugins")
        data = await r.json()
        names = [p["name"] for p in data["plugins"]]
        check(names == ["identities", "nodes", "nomadhost"], "listing: %s" % names)
        check(all(p["nav"] for p in data["plugins"]), "every plugin has a nav entry")
        r = await client.get("/api/v1/bindu/identities")
        check(r.status == 200, "identities route %s" % r.status)
        j = await r.json()
        check(j["identities"][0]["announce_erlaubt"] is False, "listing shows announce locked")
        r = await client.get("/api/v1/bindu/nomadnode")
        check(r.status == 200 and (await r.json())["enabled"] is False, "nomadnode status")
        r = await client.get("/api/v1/bindu/nodes")
        check(r.status == 200, "nodes route %s" % r.status)
        j = await r.json()
        check(j["identity"] == running, "nodes default admin identity = running one")

    # abgeschaltetes Plugin
    tmp2 = tempfile.mkdtemp()
    os.makedirs(os.path.join(tmp2, "plugins"))
    with open(os.path.join(tmp2, "plugins", "plugins.json"), "w") as f:
        f.write('{"disabled": ["nomadhost"]}')
    host2 = PluginHost(FakeChat(tmp2), None, [ROOT], config_dir=os.path.join(tmp2, "plugins"))
    host2.load()
    check(host2.status["nomadhost"]["status"] == "disabled", "disabled plugin skipped")

    # kritisches Plugin darf nicht still fehlen
    tmp3 = tempfile.mkdtemp()
    bad = os.path.join(tmp3, "plugins", "kaputt")
    os.makedirs(bad)
    with open(os.path.join(bad, "manifest.json"), "w") as f:
        f.write('{"name": "kaputt", "python": "plugin.py", "critical": true}')
    with open(os.path.join(bad, "plugin.py"), "w") as f:
        f.write("def register(ctx):\n    raise RuntimeError('boom')\n")
    host3 = PluginHost(FakeChat(tmp3), None, [os.path.join(tmp3, "plugins")])
    try:
        host3.load()
        check(False, "critical failure raises")
    except PluginError:
        check(True, "critical failure raises")
    # unkritisch: wird als Fehler gemerkt, Rest laeuft
    with open(os.path.join(bad, "manifest.json"), "w") as f:
        f.write('{"name": "kaputt", "python": "plugin.py"}')
    host4 = PluginHost(FakeChat(tmp3), None, [os.path.join(tmp3, "plugins")])
    host4.load()
    check(host4.status["kaputt"]["status"] == "error", "non-critical failure recorded")

    # Nackter Kern, Einschalten, ZIP-Installation
    import io, zipfile
    tmp5 = tempfile.mkdtemp()
    os.makedirs(os.path.join(tmp5, "plugins"))
    with open(os.path.join(tmp5, "plugins", "plugins.json"), "w") as f:
        f.write('{"enabled": []}')
    host5 = PluginHost(FakeChat(tmp5), None, [ROOT, os.path.join(tmp5, "plugins")], config_dir=os.path.join(tmp5, "plugins"))
    host5.load()
    check({v["status"] for v in host5.status.values()} == {"disabled"} and len(host5.status) == 3, "bare core: nothing loaded")
    check(host5.services == {} and host5.announce_filters == [], "bare core: no services or filters")
    host5.set_enabled("nodes", True)
    check(host5._config() == {"enabled": ["nodes"]} and host5.dirty, "enable writes whitelist")
    host6 = PluginHost(FakeChat(tmp5), None, [ROOT, os.path.join(tmp5, "plugins")], config_dir=os.path.join(tmp5, "plugins"))
    host6.load()
    check(host6.status["nodes"]["status"] == "ok" and host6.status["identities"]["status"] == "disabled", "restart loads only enabled")

    def make_zip(entries):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, c in entries.items():
                z.writestr(n, c)
        return buf.getvalue()
    good = make_zip({"hallo/manifest.json": '{"name":"hallo","title":"Hallo","python":"plugin.py"}', "hallo/plugin.py": "def register(ctx):\n    pass\n"})
    check(host6.install_zip(good) == "hallo", "zip install")
    check(os.path.isfile(os.path.join(tmp5, "plugins", "hallo", "plugin.py")), "zip extracted")
    check("hallo" not in host6._config()["enabled"], "installed plugin stays off")
    for bad_zip, what in ((make_zip({"../x/manifest.json": "{}"}), "path traversal"),
                          (make_zip({"a.txt": "x"}), "no manifest"),
                          (make_zip({"manifest.json": '{"name":"Boese Name"}'}), "bad name"),
                          (b"nope", "not a zip")):
        try:
            host6.install_zip(bad_zip)
            check(False, "rejected: " + what)
        except PluginError:
            check(True, "rejected: " + what)
    try:
        host6.remove("nodes")
        check(False, "bundled plugin cannot be removed")
    except PluginError:
        check(True, "bundled plugin cannot be removed")
    host6.remove("hallo")
    check(not os.path.exists(os.path.join(tmp5, "plugins", "hallo")), "user plugin removed")

    # Announce-Guard am echten RNS.Destination.announce
    host.install_announce_guard()
    check(getattr(RNS.Destination.announce, "_bindu_guard", False), "announce guard installed")

    print("failed: %d" % check.failed)
    return check.failed


sys.exit(1 if asyncio.run(main()) else 0)
