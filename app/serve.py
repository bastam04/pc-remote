"""Runs PC Remote.

Port 8443 is the real app (server.py), and it is HTTPS only.
Port 8000 is plain HTTP and only walks a new phone through trusting this PC. It has no
access to the keyboard, the token or pairing, and it only answers while a pairing code is active.
"""
import asyncio
import json
import sys
import time

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

import certmaker
import client
from paths import DATA

NOCACHE = {"Cache-Control": "no-store"}

setup_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

CLOSED = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>PC Remote</title></head>
<body style="font-family:-apple-system,system-ui,sans-serif;background:#111;color:#eee;padding:30px;font-size:18px;line-height:1.5">
<h1>Get a new code</h1><p>On your PC, open <b>PC Remote</b> and select <b>Pair a phone</b>. Then scan the new QR code with this phone.</p>
</body></html>"""


def setup_open():
    """True while a pairing code made by pair.py is still valid."""
    try:
        return time.time() < json.loads((DATA / "pair.json").read_text())["expires"]
    except (OSError, ValueError, KeyError, TypeError):
        return False


@setup_app.middleware("http")
async def only_while_pairing(request: Request, call_next):
    if not setup_open():
        return HTMLResponse(CLOSED, status_code=403, headers=NOCACHE)
    return await call_next(request)


@setup_app.get("/")
def setup_page():
    from server import PAGES
    return HTMLResponse(PAGES["setup.html"], headers=NOCACHE)


@setup_app.get("/info")
def info(request: Request):
    # The name is tried first because it survives a change of address. The IP is the backup.
    from server import split_host
    hosts = [certmaker.pc_name(), split_host(request.headers.get("host", ""))]
    return JSONResponse({"origins": [f"https://{h}:{client.HTTPS_PORT}" for h in hosts if h],
                         "label": certmaker.ca_label()}, headers=NOCACHE)


@setup_app.get("/pc-remote.mobileconfig")
def profile():
    return Response(certmaker.iphone_profile(), media_type="application/x-apple-aspen-config", headers=NOCACHE)


@setup_app.get("/pc-remote.crt")
def certificate():
    return Response(certmaker.ca_der(), media_type="application/x-x509-ca-cert",
                    headers={**NOCACHE, "Content-Disposition": 'attachment; filename="pc-remote.crt"'})


class SteadyProactor(asyncio.IocpProactor):
    """On Windows, Python stops listening for good when a new connection is reset at the wrong
    moment, so anyone on the Wi-Fi could take the server down. This tries again instead."""

    def accept(self, listener):
        async def keep_trying():
            while True:
                try:
                    return await asyncio.IocpProactor.accept(self, listener)
                except OSError:
                    if listener.fileno() == -1:  # really closed, because the server is stopping
                        raise
        return asyncio.ensure_future(keep_trying(), loop=self._loop)


def new_loop():
    loop = asyncio.ProactorEventLoop(SteadyProactor())

    def on_error(loop, context):
        if not isinstance(context.get("exception"), OSError):  # dropped connections are normal
            loop.default_exception_handler(context)
    loop.set_exception_handler(on_error)
    return loop


class Service:
    def __init__(self):
        certmaker.prepare(upgrade=True)
        self.config = uvicorn.Config(
            "server:app", host=client.HOST, port=client.HTTPS_PORT, access_log=False, proxy_headers=False,
            timeout_graceful_shutdown=2, ws_max_size=1_000_000,
            ws_per_message_deflate=False,  # screen pictures are JPEG, so squeezing them again only costs time
            ssl_certfile=str(certmaker.SERVER_CERT), ssl_keyfile=str(certmaker.SERVER_KEY))
        self.main = uvicorn.Server(self.config)
        self.setup = uvicorn.Server(uvicorn.Config(
            setup_app, host=client.HOST, port=client.SETUP_PORT, access_log=False, proxy_headers=False, log_level="warning",
            timeout_graceful_shutdown=2))

    def run(self):
        asyncio.run(self._run(), loop_factory=new_loop)

    def stop(self):
        self.main.should_exit = True

    async def _run(self):
        import server
        server.app.state.stop = self.stop
        # The setup page has to find out if the phone trusts the HTTPS page yet, so it may ask there
        self.setup.config.app = server.SafePages(setup_app, page="setup.html", connect="https:")
        setup = asyncio.create_task(self._serve_setup())
        watcher = asyncio.create_task(self._watch_certificate())
        try:
            await self.main.serve()
        finally:
            watcher.cancel()
            self.setup.should_exit = True
            await setup

    async def _serve_setup(self):
        try:
            await self.setup.serve()
        except SystemExit:  # uvicorn exits when the port is taken. The app itself can go on.
            print(f"[setup] port {client.SETUP_PORT} is used by another program, so new phones can't be set up", flush=True)

    async def _watch_certificate(self):
        """Start using a new certificate as soon as pair.py makes one, without a restart."""
        seen = certmaker.SERVER_CERT.stat().st_mtime_ns
        while True:
            await asyncio.sleep(1)
            try:
                now = certmaker.SERVER_CERT.stat().st_mtime_ns
                if now != seen and self.config.loaded:
                    self.config.ssl.load_cert_chain(certmaker.SERVER_CERT, certmaker.SERVER_KEY)
                    seen = now
                    print("[certificate] now using the new one", flush=True)
            except OSError:  # half written, so try again in a second
                pass


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    Service().run()
