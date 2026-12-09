"""Plugin 'nomadhost': eigener NomadNet-Node (Seiten und Dateien) an der laufenden Identity.

Announces laufen wie alle anderen durch den Announce-Filter des Hosts (Plugin 'identities').
"""

import asyncio

from aiohttp import web

from .nomadhost import NomadHost, NomadHostError


def register(ctx):
    routes = ctx.routes
    chat = ctx.chat

    async def run(fn, *args):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(*args))

    def allowed(identity_hex):
        fn = ctx.service("announce_allowed")
        return fn(identity_hex) if fn else True

    import base64 as _b64

    nh = {"host": None}

    def nomad():
        if nh["host"] is None:
            nh["host"] = NomadHost(chat, allowed)
        return nh["host"]

    def nh_fail(exc):
        return web.json_response({"error": str(exc)}, status=400)

    def autostart():
        # war der Node eingeschaltet, kommt er mit dem Start wieder und announct
        nomad().autostart()

    ctx.on_ready(autostart)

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