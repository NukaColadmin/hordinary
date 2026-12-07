"""Réponses synthétiques contrôlées à la frontière HTTP du client Godot."""

import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def start_server(scenario, observations, port):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def do_GET(self):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            observation = {"bytes_written": 0}
            observations.append(observation)
            chunk = b"MARQUEUR_HTTP_E2E" + b"x" * (4096 - len(b"MARQUEUR_HTTP_E2E"))
            self.close_connection = True
            try:
                if scenario == "E9":
                    time.sleep(12)
                    self.send_response(503)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

                self.send_response(200)
                self.send_header("Content-Length", str(10 * 1024 * 1024))
                self.send_header("Connection", "close")
                self.end_headers()
                for _ in range(2560):
                    self.wfile.write(chunk)
                    observation["bytes_written"] += len(chunk)
                    time.sleep(0.65 if scenario == "E6-lent" else 0.001)
            except OSError:
                # Annulation de la lecture ou fermeture après le verdict, selon le client.
                pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
