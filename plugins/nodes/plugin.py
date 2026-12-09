"""Plugin 'nodes': Verwaltung von RNode-Nodes ueber das Management-Protokoll (Web-Schnittstelle).

Alle Anfragen an Nodes sind blockierend (Funk kann Sekunden bis Minuten dauern) und laufen deshalb im Thread-Pool.
Gegenueber dem Node weist sich die Verwaltungs-Identity aus (Dienst 'admin_identity' des Plugins 'identities',
sonst die laufende Identity); sie muss in der Allow-Liste des Nodes stehen.
"""

import asyncio
import os

from aiohttp import web

from .provision import HASH_RE, ProvisionBackend, ProvisionError

IDENTITY_NAME = "meshchat"


class _Shim:
    """Das, was ProvisionBackend vom NomadNet-Backend von bindu erwartet, aus MeshChat gespeist."""

    def __init__(self, chat, admin):
        import RNS
        self.RNS = RNS
        self._chat = chat
        self._admin = admin  # liefert die Verwaltungs-Identity (Dienst des Plugins 'identities')
        self.data_dir = os.path.join(chat.storage_path, "bindu_nodes")
        os.makedirs(self.data_dir, mode=0o700, exist_ok=True)
        self._lock = None  # ProvisionBackend legt dann selbst eine an
        self._nodes = {}   # bekannte NomadNet-Nodes: später aus der Announce-Datenbank von MeshChat

    def _load_identity(self, name):
        # Verwaltung: die gewaehlte Verwaltungs-Identity (sonst die laufende). Sie ist unabhaengig von der Chat-Identity.
        return self._admin() if name else None



def register(ctx):
    routes = ctx.routes
    chat = ctx.chat

    def admin():
        fn = ctx.service("admin_identity")
        return fn() if fn else chat.identity

    state = {"backend": None}

    def backend():
        if state["backend"] is None:
            state["backend"] = ProvisionBackend(_Shim(chat, admin))
        return state["backend"]

    async def run(fn, *args):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(*args))

    def fail(exc):
        return web.json_response({"error": str(exc), "timeout": bool(getattr(exc, "timeout", False))}, status=502)

    def dest_of(request):
        dest = request.match_info["dest"].strip().lower()
        if not HASH_RE.match(dest):
            raise web.HTTPBadRequest(text="Hash must be 32 hex characters")
        return dest

    @routes.get("/api/v1/bindu/nodes")
    async def nodes(request):
        data = await run(backend().state)
        data["identity"] = admin().hash.hex()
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
                return web.json_response({"info": info, "schema": None, "values": {}, "schema_missing": True,
                                          "donors": getattr(exc, "donors", [])})
            return fail(exc)
        return web.json_response(data)

    @routes.post("/api/v1/bindu/nodes/{dest}/schema/fetch")
    async def schema_fetch(request):
        """Holt das Schema ueber Funk (kann Minuten dauern, Node kann haengen): nur auf ausdrueckliche Anforderung."""
        dest = dest_of(request)
        try:
            data = await run(lambda: backend().overview(dest, IDENTITY_NAME, True))
        except ProvisionError as exc:
            return fail(exc)
        return web.json_response(data)

    @routes.post("/api/v1/bindu/nodes/{dest}/schema/adopt")
    async def schema_adopt(request):
        dest = dest_of(request)
        donor = str((await request.json()).get("donor", "")) if request.can_read_body else ""
        try:
            await run(backend().adopt_schema, dest, IDENTITY_NAME, donor)
            data = await run(lambda: backend().overview(dest, IDENTITY_NAME, False))
        except ProvisionError as exc:
            return fail(exc)
        return web.json_response(data)

    @routes.post("/api/v1/bindu/nodes/{dest}/state")
    async def set_state(request):
        """Schreibt Aenderungen in den ENTWURF des Nodes. Wirksam wird erst ein Commit."""
        dest = dest_of(request)
        try:
            changes = (await request.json()).get("changes")
            return web.json_response(await run(backend().set_state, dest, IDENTITY_NAME, changes))
        except ProvisionError as exc:
            return fail(exc)

    @routes.post("/api/v1/bindu/nodes/{dest}/commit")
    async def commit(request):
        dest = dest_of(request)
        try:
            return web.json_response(await run(backend().commit, dest, IDENTITY_NAME))
        except ProvisionError as exc:
            return fail(exc)

    @routes.post("/api/v1/bindu/nodes/{dest}/discard")
    async def discard(request):
        dest = dest_of(request)
        try:
            return web.json_response(await run(backend().discard, dest, IDENTITY_NAME))
        except ProvisionError as exc:
            return fail(exc)

    @routes.get("/api/v1/bindu/nodes/log")
    async def log(request):
        since = int(request.query.get("since", "0") or 0)
        loop = asyncio.get_running_loop()
        return web.json_response(await loop.run_in_executor(None, backend().events, since))


    def drop_links():
        """Offene Links tragen noch die alte Verwaltungs-Identity (nach einem Wechsel aufrufen)."""
        b = state["backend"]
        if b is not None:
            for key in list(getattr(b, "_links", {})):
                try:
                    b._drop_link(*key)
                except Exception:
                    pass

    ctx.provide("nodes.drop_links", drop_links)
