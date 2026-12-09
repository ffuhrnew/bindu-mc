"""Plugin 'identities': mehrere Identities halten, Verwaltungs-Identity waehlen, Announce-Sperre.

Dieses Plugin ist kritisch: Es besitzt die Announce-Sperre. Laedt es nicht, startet MeshChat nicht,
statt still ohne Sperre zu announcen.
"""

import asyncio

from aiohttp import web

from . import stumm
from .identities import HASH_RE as ID_HASH_RE, IdentityError, IdentityStore, admin_identity, restart_soon


def register(ctx):
    routes = ctx.routes
    chat = ctx.chat

    stumm.init(chat.storage_dir, chat.identity.hash.hex())
    ctx.add_announce_filter(stumm.check)
    ctx.provide("announce_allowed", stumm.is_allowed)
    ctx.provide("admin_identity", lambda: admin_identity(chat))

    async def run(fn, *args):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(*args))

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
        drop = ctx.service("nodes.drop_links")
        if drop:  # offene Links tragen noch die alte Identity
            drop()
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

