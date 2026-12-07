"""Web-Schnittstelle des Nodes-Tabs (Schritt 1: nur lesend).

Alle Anfragen an Nodes sind blockierend (Funk kann Sekunden bis Minuten dauern) und laufen deshalb im Thread-Pool.
Identity gegenüber dem Node ist die Identity von MeshChat; sie muss in der Allow-Liste des Nodes stehen.
"""

import asyncio
import os

from aiohttp import web

from .provision import HASH_RE, ProvisionBackend, ProvisionError

IDENTITY_NAME = "meshchat"


class _Shim:
    """Das, was ProvisionBackend vom NomadNet-Backend von bindu erwartet, aus MeshChat gespeist."""

    def __init__(self, chat):
        import RNS
        self.RNS = RNS
        self._chat = chat
        self.data_dir = os.path.join(chat.storage_path, "bindu_nodes")
        os.makedirs(self.data_dir, mode=0o700, exist_ok=True)
        self._lock = None  # ProvisionBackend legt dann selbst eine an
        self._nodes = {}   # bekannte NomadNet-Nodes: später aus der Announce-Datenbank von MeshChat

    def _load_identity(self, name):
        return self._chat.identity if name else None


def register_routes(routes, chat):
    state = {"backend": None}

    def backend():
        if state["backend"] is None:
            state["backend"] = ProvisionBackend(_Shim(chat))
        return state["backend"]

    async def run(fn, *args):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(*args))

    def fail(exc):
        return web.json_response({"error": str(exc), "timeout": bool(getattr(exc, "timeout", False))}, status=502)

    def dest_of(request):
        dest = request.match_info["dest"].strip().lower()
        if not HASH_RE.match(dest):
            raise web.HTTPBadRequest(text="Hash muss aus 32 Hex-Zeichen bestehen")
        return dest

    @routes.get("/api/v1/bindu/nodes")
    async def nodes(request):
        data = await run(backend().state)
        data["identity"] = chat.identity.hash.hex()
        return web.json_response(data)

    @routes.post("/api/v1/bindu/nodes/{dest}/add")
    async def add(request):
        dest = dest_of(request)
        body = await request.json() if request.can_read_body else {}
        await run(backend().rename, dest, (body or {}).get("name") or dest[:8])
        return web.json_response({})

    @routes.post("/api/v1/bindu/nodes/{dest}/forget")
    async def forget(request):
        await run(backend().forget, dest_of(request))
        return web.json_response({})

    @routes.post("/api/v1/bindu/nodes/{dest}/ping")
    async def ping(request):
        try:
            return web.json_response(await run(backend().ping, dest_of(request), IDENTITY_NAME))
        except ProvisionError as exc:
            return fail(exc)

    @routes.post("/api/v1/bindu/nodes/{dest}/status")
    async def status(request):
        """Nur lesend: Info und aktuelle Werte; kein Schema über Funk (allow_fetch=False)."""
        dest = dest_of(request)
        try:
            data = await run(lambda: backend().overview(dest, IDENTITY_NAME, False))
        except ProvisionError as exc:
            if exc.__class__.__name__ == "SchemaMissing":
                info = await run(backend().info, dest, IDENTITY_NAME)
                return web.json_response({"info": info, "schema": None, "values": {}, "schema_missing": True})
            return fail(exc)
        return web.json_response(data)

    @routes.get("/api/v1/bindu/nodes/log")
    async def log(request):
        since = int(request.query.get("since", "0") or 0)
        loop = asyncio.get_running_loop()
        return web.json_response(await loop.run_in_executor(None, backend().events, since))

    # -- Identitaeten ------------------------------------------------------------------------------------------
    from .identities import HASH_RE as ID_HASH_RE, IdentityError, IdentityStore, restart_soon

    ids = {"store": None}

    def idstore():
        if ids["store"] is None:
            ids["store"] = IdentityStore(chat)
        return ids["store"]

    def id_hash(request):
        h = request.match_info["hash"].strip().lower()
        if not ID_HASH_RE.match(h):
            raise web.HTTPBadRequest(text="Hash muss aus 32 Hex-Zeichen bestehen")
        return h

    async def body(request):
        try:
            data = await request.json()
        except Exception:
            raise web.HTTPBadRequest(text="Ungueltige Anfrage")
        return data if isinstance(data, dict) else {}

    def id_fail(exc):
        return web.json_response({"error": str(exc)}, status=400)

    @routes.get("/api/v1/bindu/identities")
    async def identities(request):
        return web.json_response(await run(idstore().listing))

    @routes.post("/api/v1/bindu/identities/import")
    async def identity_import(request):
        data = await body(request)
        text = str(data.get("base64", ""))
        if len(text) > 400:
            return id_fail(IdentityError("Eingabe zu lang."))
        try:
            h = await run(idstore().add_base64, text, str(data.get("name", "")))
        except IdentityError as exc:
            return id_fail(exc)
        return web.json_response({"hash": h})

    @routes.post("/api/v1/bindu/identities/generate")
    async def identity_generate(request):
        data = await body(request)
        h = await run(idstore().generate, str(data.get("name", "")))
        return web.json_response({"hash": h})

    @routes.post("/api/v1/bindu/identities/{hash}/rename")
    async def identity_rename(request):
        data = await body(request)
        try:
            await run(idstore().rename, id_hash(request), str(data.get("name", "")))
        except IdentityError as exc:
            return id_fail(exc)
        return web.json_response({})

    @routes.post("/api/v1/bindu/identities/{hash}/remove")
    async def identity_remove(request):
        try:
            await run(idstore().remove, id_hash(request))
        except IdentityError as exc:
            return id_fail(exc)
        return web.json_response({})

    @routes.post("/api/v1/bindu/identities/{hash}/activate")
    async def identity_activate(request):
        h = id_hash(request)
        if h == chat.identity.hash.hex():
            return id_fail(IdentityError("Diese Identity laeuft schon."))
        try:
            await run(idstore().activate, h)
        except IdentityError as exc:
            return id_fail(exc)
        restart_soon()
        return web.json_response({"restarting": True})
