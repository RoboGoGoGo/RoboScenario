"""Run the pinned RoboPhysics task viewer on loopback with a managed process identity."""

import http.client
import json
import os
import webbrowser

API_REVISION = "roboscenario-native-v1"


def app_url(port):
    return f"http://127.0.0.1:{port}/"


def running_app(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", "/api/app")
        response = connection.getresponse()
        value = json.loads(response.read(100000)) if response.status == 200 else None
        if isinstance(value, dict) and value.get("product") == "roboscenario":
            return value
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return None


def make_server(port, workspace, server_instance=None):
    from robophysics.viewer import _server

    # Reuse the pinned package's scene controls and browser renderer. Add only
    # the identity endpoint used to start, reuse and stop our own server.
    server = _server("drawer", None, 42, port)
    identity = json.dumps(
        {
            "product": "roboscenario",
            "api_revision": API_REVISION,
            "workspace": str(workspace),
            "server_pid": os.getpid(),
            "server_instance": server_instance,
        }
    ).encode()

    class Handler(server.RequestHandlerClass):
        def do_GET(self):
            if self.path != "/api/app":
                return super().do_GET()
            if self.headers.get("Host") != f"127.0.0.1:{server.server_port}":
                return self.send_error(404)
            self._send(identity, "application/json")

    server.RequestHandlerClass = Handler
    return server


def serve(*, port, workspace, no_browser=False, server_instance=None):
    with make_server(port, workspace, server_instance) as server:
        url = app_url(server.server_port)
        print(f"RoboScenario · RoboPhysics task viewer\n{url}", flush=True)
        if not no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
