# license_proxy.py
# Minimal HTTP proxy server that forwards Widevine license requests to the KMS.
# Runs on localhost, receives the raw challenge from ISA, forwards to KMS,
# returns the raw license response. This gives us full control over headers.
#
# ISA is pointed at http://127.0.0.1:<free port>/widevine?cd=... (the OS picks the port)
# instead of directly at kms.corridordigital.com

import threading
import requests
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib import parse as urllib_parse
from resources.lib import kodi
from resources.lib.constants import UA, ORIGIN, KMS_BASE


class LicenseHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        kodi.log('LicenseProxy: ' + (format % args))

    def do_POST(self):
        # Read the raw Widevine challenge from ISA
        content_length = int(self.headers.get('Content-Length', 0))
        challenge = self.rfile.read(content_length)
        kodi.log('LicenseProxy: received challenge {} bytes'.format(len(challenge)))

        # Reconstruct the real KMS URL from our path (ISA sends /widevine?cd=...)
        kms_url = KMS_BASE + self.path

        # Forward to KMS with exact headers the browser uses - no Content-Type
        try:
            resp = requests.post(
                kms_url,
                data=challenge,
                headers={
                    'User-Agent': UA,
                    'Origin': ORIGIN,
                    'Referer': ORIGIN + '/',
                    'Accept': '*/*',
                },
                timeout=15,
            )
            kodi.log('LicenseProxy: KMS responded HTTP {}'.format(resp.status_code))

            if resp.status_code == 200:
                self.send_response(200)
                self.send_header('Content-Type', 'application/octet-stream')
                self.send_header('Content-Length', str(len(resp.content)))
                self.end_headers()
                self.wfile.write(resp.content)
            else:
                kodi.log('LicenseProxy: KMS error body: ' + resp.text[:200])
                self.send_response(resp.status_code)
                self.end_headers()

        except Exception as e:
            kodi.log('LicenseProxy: request failed: ' + str(e), level=4)
            self.send_response(500)
            self.end_headers()


class LicenseProxy:
    """Start a local license proxy server in a background thread."""

    def __init__(self):
        self._server = None
        self._thread = None

    @property
    def port(self):
        return self._server.server_address[1] if self._server else None

    def start(self):
        if self._server:
            return
        # Port 0 = let the OS choose a free port, so a lingering instance or
        # another program can never make the next playback fail to bind.
        self._server = HTTPServer(('127.0.0.1', 0), LicenseHandler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        kodi.log('LicenseProxy: started on port {}'.format(self.port))

    def stop(self):
        if self._server:
            if self._thread and self._thread.is_alive():
                self._server.shutdown()
            self._server.server_close()  # release the socket
            self._server = None
            kodi.log('LicenseProxy: stopped')

    def license_url(self, real_kms_url):
        """Replace the kms host with our local proxy (call after start())."""
        parsed = urllib_parse.urlparse(real_kms_url)
        proxied = parsed._replace(
            scheme='http',
            netloc='127.0.0.1:{}'.format(self.port)
        )
        return urllib_parse.urlunparse(proxied)
