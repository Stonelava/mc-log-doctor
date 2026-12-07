import contextlib
import http.client
import io
import json
import threading
import unittest

from mc_log_doctor.cli import main
from mc_log_doctor.web import EXAMPLE_LOG, make_server, render_page


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, method, path, body=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Host": host} if host else {}
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def test_page_is_served(self):
        status, data = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"mc-log-doctor", data)

    def test_page_never_uses_innerhtml(self):
        # Log text is untrusted, so results must be written with textContent only.
        self.assertNotIn("innerHTML", render_page())

    def test_example_is_embedded_safely(self):
        page = render_page()
        self.assertNotIn("__EXAMPLE__", page)
        self.assertNotIn("</script><", page)

    def test_analyze_endpoint(self):
        status, data = self.request("POST", "/api/analyze", body=EXAMPLE_LOG.encode("utf-8"))
        self.assertEqual(status, 200)
        report = json.loads(data)
        titles = [f["title"] for f in report["findings"]]
        self.assertIn("Missing dependency: Vault", titles)
        self.assertEqual(report["lag_events"], 2)

    def test_non_local_host_header_is_refused(self):
        status, _ = self.request("GET", "/", host="evil.example.com")
        self.assertEqual(status, 403)
        status, _ = self.request("POST", "/api/analyze", body=b"x", host="evil.example.com")
        self.assertEqual(status, 403)

    def test_unknown_paths(self):
        self.assertEqual(self.request("GET", "/nope")[0], 404)
        self.assertEqual(self.request("POST", "/nope", body=b"x")[0], 404)

    def test_oversized_body_is_rejected(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.putrequest("POST", "/api/analyze")
        conn.putheader("Content-Length", str(50 * 1024 * 1024))
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 413)
        conn.close()


class CliServeTests(unittest.TestCase):
    def test_no_arguments_is_an_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            main([])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("--serve", err.getvalue())


if __name__ == "__main__":
    unittest.main()
