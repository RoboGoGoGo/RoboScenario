"""Run the pinned RoboPhysics task viewer on loopback with a managed process identity."""

import http.client
import json
import os
import webbrowser

API_REVISION = "roboscenario-native-v2"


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

    # The pinned renderer expects the numeric loopback address on both routes.
    server = _server("drawer", None, 42, port)
    address = f"127.0.0.1:{server.server_port}"
    alias = f"localhost:{server.server_port}"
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
        def _local_request(self, *, post=False):
            # Check the original host and same-origin pair before mapping the
            # localhost alias to the address expected by the upstream renderer.
            hosts = self.headers.get_all("Host", [])
            if len(hosts) != 1 or hosts[0].lower() not in (address, alias):
                return False
            if post:
                if self.headers.get_all("Origin", []) != ["http://" + hosts[0].lower()]:
                    return False
                self.headers.replace_header("Origin", "http://" + address)
            self.headers.replace_header("Host", address)
            self.path = self.path.partition("?")[0]
            return True

        def do_GET(self):
            if not self._local_request():
                return self.send_error(404)
            if self.path == "/api/app":
                return self._send(identity, "application/json")
            if self.path == "/favicon.ico":
                self.send_response(204)
                return self.end_headers()
            return super().do_GET()

        def do_POST(self):
            if not self._local_request(post=True):
                return self.send_error(403)
            return super().do_POST()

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
