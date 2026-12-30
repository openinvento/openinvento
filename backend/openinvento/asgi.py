"""
ASGI config for openinvento project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.0/howto/deployment/asgi/
"""

import os

from asgiref.sync import sync_to_async
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'openinvento.settings')

django_application = get_asgi_application()


class MCPRouter:
    """Route authenticated Streamable HTTP MCP requests and all other traffic to Django."""

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path", "").rstrip("/") != "/api/mcp/server":
            return await django_application(scope, receive, send)

        from account_auth.models import InstanceSettings

        enabled = await sync_to_async(
            lambda: "mcp" in InstanceSettings.get_solo().enabled_modules,
            thread_sensitive=True,
        )()
        if not enabled:
            await self.respond(send, 404, b'{"detail":"Not found."}')
            return

        from modules.mcp.models import MCPAccessToken, MCPSettings

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        authorization = headers.get(b"authorization", b"").decode("latin1").split()
        token = await sync_to_async(MCPAccessToken.authenticate, thread_sensitive=True)(
            authorization[1] if len(authorization) == 2 and authorization[0].lower() == "bearer" else ""
        )
        if token is None:
            await self.respond(send, 401, b'{"detail":"Bearer token required or invalid."}', [(b"www-authenticate", b"Bearer")])
            return
        enabled = await sync_to_async(
            lambda: MCPSettings.objects.filter(inventory=token.inventory, enabled=True).exists(), thread_sensitive=True
        )()
        if not enabled:
            await self.respond(send, 403, b'{"detail":"MCP is disabled for this inventory."}')
            return
        from modules.mcp.server import create_server

        server = await sync_to_async(create_server, thread_sensitive=True)(token.inventory)
        mcp_application = server.streamable_http_app()
        async with mcp_application.router.lifespan_context(mcp_application):
            await mcp_application(scope, receive, send)

    @staticmethod
    async def respond(send, status, body, extra_headers=()):
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), *extra_headers]})
        await send({"type": "http.response.body", "body": body})


application = MCPRouter()
