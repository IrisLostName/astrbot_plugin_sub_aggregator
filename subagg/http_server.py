from __future__ import annotations

import asyncio
import hmac

from aiohttp import web

from .state import StateStore


class SubscriptionHttpServer:
    def __init__(self, state: StateStore, *, host: str, port: int, path_prefix: str, access_token: str, health_path: str):
        self.state = state
        self.host = host
        self.port = int(port)
        self.path_prefix = "/" + path_prefix.strip("/")
        self.access_token = access_token
        self.health_path = health_path if health_path.startswith("/") else "/" + health_path
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self._lifecycle_lock = asyncio.Lock()

    @property
    def is_running(self) -> bool:
        listener = self._site._server if self._site is not None else None
        return listener is not None and listener.is_serving()

    async def start(self) -> None:
        async with self._lifecycle_lock:
            if self.is_running:
                return
            await self._stop_locked()
            app = web.Application()
            app.router.add_get(self.health_path, self.handle_health)
            app.router.add_get(f"{self.path_prefix}/{{token}}", self.handle_subscription)
            app.router.add_get(f"{self.path_prefix}/{{token}}/clash", self.handle_clash_subscription)
            app.router.add_get(f"{self.path_prefix}/{{token}}/singbox", self.handle_singbox_subscription)
            app.router.add_get(f"{self.path_prefix}/{{token}}/node-list", self.handle_node_list_subscription)
            runner = web.AppRunner(app)
            try:
                await runner.setup()
                site = web.TCPSite(runner, self.host, self.port)
                await site.start()
            except BaseException:
                # Cancellation and bind failures must not leave a fake live runner.
                await runner.cleanup()
                raise
            self._runner = runner
            self._site = site

    async def stop(self) -> None:
        async with self._lifecycle_lock:
            await self._stop_locked()

    async def _stop_locked(self) -> None:
        runner = self._runner
        self._runner = None
        self._site = None
        if runner is not None:
            await runner.cleanup()

    async def handle_health(self, request: web.Request) -> web.Response:
        return web.Response(status=204)

    def _validate_token(self, request: web.Request) -> None:
        token = request.match_info.get("token", "")
        if not self.access_token or not hmac.compare_digest(token, self.access_token):
            raise web.HTTPNotFound()

    async def handle_subscription(self, request: web.Request) -> web.Response:
        self._validate_token(request)
        output = self.state.load_output()
        if not output:
            raise web.HTTPServiceUnavailable(text="subscription is not ready")
        return web.Response(text=output, content_type="text/yaml", charset="utf-8")

    async def handle_clash_subscription(self, request: web.Request) -> web.Response:
        self._validate_token(request)
        output = self.state.load_output()
        if not output:
            raise web.HTTPServiceUnavailable(text="clash subscription is not ready")
        return web.Response(text=output, content_type="text/yaml", charset="utf-8")

    async def handle_singbox_subscription(self, request: web.Request) -> web.Response:
        self._validate_token(request)
        output = self.state.load_singbox_output()
        if not output:
            raise web.HTTPServiceUnavailable(text="sing-box subscription is not ready")
        return web.Response(text=output, content_type="application/json", charset="utf-8")

    async def handle_node_list_subscription(self, request: web.Request) -> web.Response:
        self._validate_token(request)
        output = self.state.load_node_list_output()
        if not output:
            raise web.HTTPServiceUnavailable(text="node list subscription is not ready")
        return web.Response(text=output, content_type="text/plain", charset="utf-8")
