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
        # Verwaltung: die gewaehlte Verwaltungs-Identity (sonst die laufende). Sie ist unabhaengig von der Chat-Identity.
        from .identities import admin_identity
        return admin_identity(self._chat) if name else None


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
            raise web.HTTPBadRequest(text="Hash must be 32 hex characters")
        return dest

    @routes.get("/api/v1/bindu/nodes")
    async def nodes(request):
        data = await run(backend().state)
        from .identities import admin_identity
        data["identity"] = admin_identity(chat).hash.hex()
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
            raise web.HTTPBadRequest(text="Hash must be 32 hex characters")
        return h

    async def body(request):
        try:
            data = await request.json()
        except Exception:
            raise web.HTTPBadRequest(text="Invalid request")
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
            return id_fail(IdentityError("Input too long."))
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

    @routes.post("/api/v1/bindu/identities/{hash}/announce")
    async def identity_announce_allowed(request):
        data = await body(request)
        try:
            await run(idstore().set_announce, id_hash(request), bool(data.get("erlaubt")))
        except IdentityError as exc:
            return id_fail(exc)
        return web.json_response({})

    @routes.post("/api/v1/bindu/identities/{hash}/verwaltung")
    async def identity_admin(request):
        try:
            await run(idstore().set_admin, id_hash(request))
        except IdentityError as exc:
            return id_fail(exc)
        b = state["backend"]
        if b is not None:  # offene Links tragen noch die alte Identity
            for key in list(getattr(b, "_links", {})):
                try:
                    b._drop_link(*key)
                except Exception:
                    pass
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
            return id_fail(IdentityError("This identity is already running."))
        try:
            await run(idstore().activate, h)
        except IdentityError as exc:
            return id_fail(exc)
        restart_soon()
        return web.json_response({"restarting": True})

    # -- Eigener NomadNet-Node ---------------------------------------------------------------------------------
    import base64 as _b64
    from .nomadhost import NomadHost, NomadHostError

    nh = {"host": None}

    def nomad():
        if nh["host"] is None:
            nh["host"] = NomadHost(chat)
        return nh["host"]

    def nh_fail(exc):
        return web.json_response({"error": str(exc)}, status=400)

    try:
        nomad().autostart()  # war der Node eingeschaltet, kommt er mit dem Start wieder und announct
    except Exception as exc:
        import logging
        logging.getLogger("bindu.nomadhost").warning("Node-Autostart fehlgeschlagen: %s", exc)

    @routes.get("/api/v1/bindu/nomadnode")
    async def nomad_status(request):
        return web.json_response(await run(nomad().status))

    @routes.post("/api/v1/bindu/nomadnode/config")
    async def nomad_config(request):
        data = await body(request)
        try:
            await run(lambda: nomad().configure(
                enabled=data.get("enabled"), name=data.get("name"), interval_min=data.get("interval_min")))
        except NomadHostError as exc:
            return nh_fail(exc)
        return web.json_response(await run(nomad().status))

    @routes.post("/api/v1/bindu/nomadnode/announce")
    async def nomad_announce(request):
        try:
            await run(nomad().announce)
        except NomadHostError as exc:
            return nh_fail(exc)
        return web.json_response(await run(nomad().status))

    @routes.get("/api/v1/bindu/nomadnode/pages/{name}")
    async def nomad_page_get(request):
        try:
            name = nomad().check_name(request.match_info["name"], mu=True)
            return web.json_response({"name": name, "content": await run(nomad().read_page, name)})
        except NomadHostError as exc:
            return nh_fail(exc)

    @routes.put("/api/v1/bindu/nomadnode/pages/{name}")
    async def nomad_page_put(request):
        data = await body(request)
        try:
            name = await run(nomad().write_page, request.match_info["name"], str(data.get("content", "")))
        except NomadHostError as exc:
            return nh_fail(exc)
        return web.json_response({"name": name})

    @routes.delete("/api/v1/bindu/nomadnode/pages/{name}")
    async def nomad_page_del(request):
        try:
            await run(nomad().delete_page, request.match_info["name"])
        except NomadHostError as exc:
            return nh_fail(exc)
        return web.json_response({})

    @routes.put("/api/v1/bindu/nomadnode/files/{name}")
    async def nomad_file_put(request):
        data = await body(request)
        try:
            raw = _b64.b64decode(str(data.get("base64", "")), validate=True)
        except Exception:
            return nh_fail(NomadHostError("The file is not valid Base64."))
        try:
            name = await run(nomad().write_file, request.match_info["name"], raw)
        except NomadHostError as exc:
            return nh_fail(exc)
        return web.json_response({"name": name})

    @routes.delete("/api/v1/bindu/nomadnode/files/{name}")
    async def nomad_file_del(request):
        try:
            await run(nomad().delete_file, request.match_info["name"])
        except NomadHostError as exc:
            return nh_fail(exc)
        return web.json_response({})
