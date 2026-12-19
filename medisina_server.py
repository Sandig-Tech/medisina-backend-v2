from bottle import ServerAdapter
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler
from log import log


class ThreadedWSGIServer(ThreadingMixIn, WSGIServer):
    # One slow request (e.g. waiting on Supabase Auth) must not block the others.
    daemon_threads = True


class MedisinaServer(ServerAdapter):
    def run(self, handler):

        class RequestHandler(WSGIRequestHandler):
            def address_string(self):
                # Behind Koyeb/Vercel/etc. the real client is the last X-Forwarded-For hop.
                xff = self.headers.get("X-Forwarded-For")
                if xff:
                    return [ip.strip() for ip in xff.split(",")][-1]
                return super().address_string()

            def log_message(self, format, *args):
                log.info(f"{self.address_string()} - {format % args}")

        srv = ThreadedWSGIServer((self.host, self.port), RequestHandler)
        srv.set_app(handler)
        srv.serve_forever()
