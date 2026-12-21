from asgiref.sync import async_to_sync
from asgiref.testing import ApplicationCommunicator
from django.test import TestCase
from unittest.mock import patch

from account_auth.models import InstanceSettings
from openinvento.asgi import application


class MCPModuleASGITests(TestCase):
    def test_disabled_mcp_module_routes_server_path_to_django(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["ai_assistant"]
        settings.save(update_fields=("enabled_modules",))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/mcp/server",
            "raw_path": b"/api/mcp/server",
            "query_string": b"",
            "headers": [(b"host", b"testserver")],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }

        async def django_not_found(scope, receive, send):
            await send({
                "type": "http.response.start",
                "status": 404,
                "headers": [(b"content-type", b"application/json")],
            })
            await send({"type": "http.response.body", "body": b'{"detail":"Not found."}'})

        async def make_request():
            communicator = ApplicationCommunicator(application, scope)
            await communicator.send_input({"type": "http.request", "body": b"", "more_body": False})
            response_start = await communicator.receive_output(timeout=5)
            await communicator.receive_output(timeout=5)
            await communicator.wait(timeout=5)
            return response_start["status"]

        with patch("openinvento.asgi.django_application", new=django_not_found):
            self.assertEqual(async_to_sync(make_request)(), 404)
