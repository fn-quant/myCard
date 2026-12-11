"""End-to-end tests over real HTTP using the standard library only.

Run from the backend folder:
    python -m unittest discover -s tests -v
"""

import http.client
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.db import init_db  # noqa: E402
from app.main import Config, make_server  # noqa: E402

PASSWORD = "password123"


class Result(object):
    def __init__(self, status, payload, headers):
        self.status = status
        self.json = payload
        self.headers = headers  # list of (name, value)

    def header(self, name):
        for k, v in self.headers:
            if k.lower() == name.lower():
                return v
        return None


class Client(object):
    """Tiny HTTP client that keeps cookies like a browser would."""

    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if self.cookies:
            headers["Cookie"] = "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items())
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = resp.getheaders()
        status = resp.status
        conn.close()

        for k, v in resp_headers:
            if k.lower() == "set-cookie":
                self._store_cookie(v)
        payload = json.loads(raw.decode("utf-8")) if raw else None
        return Result(status, payload, resp_headers)

    def _store_cookie(self, header):
        pair, _, attrs = header.partition(";")
        name, _, value = pair.partition("=")
        if "max-age=0" in attrs.lower() or value == "":
            self.cookies.pop(name, None)
        else:
            self.cookies[name] = value

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, body=None):
        return self.request("POST", path, body if body is not None else {})

    def put(self, path, body):
        return self.request("PUT", path, body)

    def patch(self, path, body):
        return self.request("PATCH", path, body)

    def delete(self, path):
        return self.request("DELETE", path)


class ServerTestCase(unittest.TestCase):
    web_dir = None  # subclasses may set a folder for static tests

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="mycard-test-")
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        self.db_path = os.path.join(self.tmpdir, "test.db")
        init_db(self.db_path)
        self.config = Config(
            db_path=self.db_path,
            web_dir=self.web_dir,
            ip_secret="test-secret",
            rate_limit=1000,  # relaxed; the rate-limit test lowers it
            rate_window=60,
        )
        self.server = make_server(self.config, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def new_client(self):
        return Client(self.port)

    def signup(self, client, email="owner@example.com", password=PASSWORD):
        r = client.post("/api/auth/register", {"email": email, "password": password})
        self.assertEqual(r.status, 201, r.json)
        r = client.post("/api/auth/login", {"email": email, "password": password})
        self.assertEqual(r.status, 200, r.json)
        return r.json


class AuthTests(ServerTestCase):
    def test_register_then_login_default_card(self):
        c = self.new_client()
        r = c.post("/api/auth/register", {"email": "Hello@Example.com", "password": PASSWORD})
        self.assertEqual(r.status, 201)
        self.assertEqual(r.json["email"], "hello@example.com")
        self.assertTrue(r.json["slug"])
        self.assertIn("id", r.json)

        self.assertEqual(c.get("/api/card").status, 401)
        login = c.post("/api/auth/login", {"email": "hello@example.com", "password": PASSWORD})
        self.assertEqual(login.status, 200)
        card = c.get("/api/card").json
        self.assertEqual(card["slug"], r.json["slug"])
        self.assertEqual(card["title"], "Merry Christmas")
        self.assertEqual(card["body"], "")
        self.assertEqual(card["signature"], "")
        self.assertTrue(card["updated_at"])

    def test_password_is_hashed_in_db(self):
        self.signup(self.new_client())
        conn = sqlite3.connect(self.db_path)
        try:
            (stored,) = conn.execute("SELECT password_hash FROM users").fetchone()
        finally:
            conn.close()
        self.assertNotIn(PASSWORD, stored)
        self.assertTrue(stored.startswith("pbkdf2_sha256$100000$"))

    def test_duplicate_email_is_409(self):
        c = self.new_client()
        payload = {"email": "dup@example.com", "password": PASSWORD}
        self.assertEqual(c.post("/api/auth/register", payload).status, 201)
        r = c.post("/api/auth/register", payload)
        self.assertEqual(r.status, 409)
        self.assertIsInstance(r.json["detail"], str)

    def test_short_password_is_422_with_detail(self):
        r = self.new_client().post("/api/auth/register", {"email": "a@example.com", "password": "short"})
        self.assertEqual(r.status, 422)
        self.assertIsInstance(r.json["detail"], str)

    def test_login_sets_session_cookie_and_me_works(self):
        c = self.new_client()
        account = self.signup(c)
        self.assertIn("session", c.cookies)
        me = c.get("/api/auth/me")
        self.assertEqual(me.status, 200)
        self.assertEqual(me.json["slug"], account["slug"])

    def test_wrong_password_and_unknown_email_are_401(self):
        self.signup(self.new_client())
        other = self.new_client()
        r = other.post("/api/auth/login", {"email": "owner@example.com", "password": "wrong-pass"})
        self.assertEqual(r.status, 401)
        self.assertNotIn("session", other.cookies)
        r = other.post("/api/auth/login", {"email": "nobody@example.com", "password": PASSWORD})
        self.assertEqual(r.status, 401)

    def test_logout_clears_session(self):
        c = self.new_client()
        self.signup(c)
        self.assertEqual(c.get("/api/auth/me").status, 200)
        self.assertEqual(c.post("/api/auth/logout").status, 204)
        self.assertNotIn("session", c.cookies)
        self.assertEqual(c.get("/api/auth/me").status, 401)

    def test_protected_endpoints_return_401_without_login(self):
        c = self.new_client()
        self.assertEqual(c.get("/api/auth/me").status, 401)
        self.assertEqual(c.get("/api/card").status, 401)
        self.assertEqual(c.put("/api/card", {"title": "x"}).status, 401)
        self.assertEqual(c.get("/api/stats").status, 401)
        self.assertEqual(c.get("/api/visits").status, 401)
        self.assertEqual(c.get("/api/messages").status, 401)
        self.assertEqual(c.patch("/api/messages/1", {"is_read": True}).status, 401)
        self.assertEqual(c.delete("/api/messages/1").status, 401)

    def test_forged_session_is_401(self):
        c = self.new_client()
        c.cookies["session"] = "not-a-real-token"
        self.assertEqual(c.get("/api/auth/me").status, 401)


class CardTests(ServerTestCase):
    def test_owner_update_is_visible_on_public_card(self):
        owner = self.new_client()
        account = self.signup(owner)
        r = owner.put("/api/card", {"title": "Our Christmas", "body": "Hello", "signature": "Mom"})
        self.assertEqual(r.status, 200)
        self.assertEqual(r.json["slug"], account["slug"])
        self.assertEqual(r.json["title"], "Our Christmas")
        self.assertTrue(r.json["updated_at"])

        public = self.new_client().get("/api/c/%s" % account["slug"])
        self.assertEqual(public.status, 200)
        self.assertEqual(public.json, {"title": "Our Christmas", "body": "Hello", "signature": "Mom"})

    def test_put_card_validation(self):
        owner = self.new_client()
        self.signup(owner)
        self.assertEqual(owner.put("/api/card", {"title": "x" * 101}).status, 422)
        self.assertEqual(owner.put("/api/card", {"title": "ok", "body": "x" * 2001}).status, 422)
        self.assertEqual(owner.put("/api/card", {"title": "ok", "signature": "x" * 51}).status, 422)
        self.assertEqual(owner.put("/api/card", {"body": "no title"}).status, 422)
        self.assertEqual(owner.put("/api/card", {"title": "x" * 100, "body": "x" * 2000, "signature": "x" * 50}).status, 200)

    def test_unknown_slug_is_404(self):
        r = self.new_client().get("/api/c/does-not-exist")
        self.assertEqual(r.status, 404)
        self.assertIsInstance(r.json["detail"], str)

    def test_cards_are_per_user(self):
        a = self.new_client()
        a_account = self.signup(a)
        b = self.new_client()
        b_account = self.signup(b, email="other@example.com")
        b.put("/api/card", {"title": "Other card"})
        self.assertEqual(a.get("/api/card").json["slug"], a_account["slug"])
        self.assertEqual(b.get("/api/card").json["slug"], b_account["slug"])
        self.assertEqual(a.get("/api/card").json["title"], "Merry Christmas")


class VisitStatsTests(ServerTestCase):
    def test_vid_cookie_is_issued_once(self):
        owner = self.new_client()
        account = self.signup(owner)
        visitor = self.new_client()
        first = visitor.get("/api/c/%s" % account["slug"])
        self.assertIsNotNone(first.header("Set-Cookie"))
        self.assertIn("vid", visitor.cookies)
        vid = visitor.cookies["vid"]

        second = visitor.get("/api/c/%s" % account["slug"])
        self.assertIsNone(second.header("Set-Cookie"))
        self.assertEqual(visitor.cookies["vid"], vid)

    def test_visits_recorded_and_in_stats(self):
        owner = self.new_client()
        account = self.signup(owner)
        slug = account["slug"]

        a = self.new_client()
        a.request("GET", "/api/c/%s" % slug)
        a.request("GET", "/api/c/%s" % slug)
        b = self.new_client()
        b.request("GET", "/api/c/%s" % slug)

        stats = owner.get("/api/stats?range=all").json
        self.assertEqual(stats["total_visits"], 3)
        self.assertEqual(stats["unique_visitors"], 2)
        self.assertEqual(stats["new_messages"], 0)
        self.assertEqual(stats["unread_messages"], 0)
        self.assertEqual(sum(d["visits"] for d in stats["daily"]), 3)
        for d in stats["daily"]:
            self.assertEqual(len(d["date"]), 10)

        visits = owner.get("/api/visits?range=all").json
        self.assertEqual(visits["total"], 3)
        self.assertEqual(len(visits["items"]), 3)
        for item in visits["items"]:
            self.assertEqual(len(item["visitor_id"]), 8)

    def test_referrer_is_recorded(self):
        owner = self.new_client()
        account = self.signup(owner)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/api/c/%s" % account["slug"], headers={"Referer": "https://example.com/x"})
        conn.getresponse().read()
        conn.close()
        items = owner.get("/api/visits?range=all").json["items"]
        self.assertEqual(items[0]["referrer"], "https://example.com/x")

    def test_range_and_pagination(self):
        owner = self.new_client()
        account = self.signup(owner)
        for _ in range(3):
            self.new_client().get("/api/c/%s" % account["slug"])

        self.assertEqual(owner.get("/api/stats?range=today").json["total_visits"], 3)
        seven = owner.get("/api/stats?range=7d").json
        self.assertEqual(seven["total_visits"], 3)
        self.assertEqual(len(seven["daily"]), 7)

        page = owner.get("/api/visits?range=all&limit=2&offset=0").json
        self.assertEqual(page["total"], 3)
        self.assertEqual(len(page["items"]), 2)
        self.assertEqual(len(owner.get("/api/visits?range=all&limit=2&offset=2").json["items"]), 1)

    def test_invalid_range_is_422(self):
        owner = self.new_client()
        self.signup(owner)
        r = owner.get("/api/stats?range=year")
        self.assertEqual(r.status, 422)
        self.assertIsInstance(r.json["detail"], str)


class MessageTests(ServerTestCase):
    def post_message(self, client, slug, **fields):
        payload = {"body": "Merry Christmas!"}
        payload.update(fields)
        return client.post("/api/c/%s/messages" % slug, payload)

    def test_post_and_owner_reads_message(self):
        owner = self.new_client()
        slug = self.signup(owner)["slug"]
        r = self.post_message(self.new_client(), slug, name="Mina", body="  See you soon!  ")
        self.assertEqual(r.status, 201)
        self.assertGreater(r.json["id"], 0)
        self.assertTrue(r.json["created_at"])

        listing = owner.get("/api/messages").json
        self.assertEqual(listing["total"], 1)
        item = listing["items"][0]
        self.assertEqual(item["id"], r.json["id"])
        self.assertEqual(item["name"], "Mina")
        self.assertEqual(item["body"], "See you soon!")
        self.assertFalse(item["is_read"])

        stats = owner.get("/api/stats?range=all").json
        self.assertEqual(stats["new_messages"], 1)
        self.assertEqual(stats["unread_messages"], 1)

    def test_message_validation(self):
        owner = self.new_client()
        slug = self.signup(owner)["slug"]
        v = self.new_client()
        self.assertEqual(self.post_message(v, slug, body="").status, 422)
        self.assertEqual(self.post_message(v, slug, body="   ").status, 422)
        self.assertEqual(self.post_message(v, slug, body="x" * 201).status, 422)
        self.assertEqual(self.post_message(v, slug, body="ok", name="n" * 31).status, 422)
        self.assertEqual(self.post_message(v, "no-such-slug").status, 404)

    def test_honeypot_returns_201_and_stores_nothing(self):
        owner = self.new_client()
        slug = self.signup(owner)["slug"]
        r = self.post_message(self.new_client(), slug, body="buy now", website="http://spam.example")
        self.assertEqual(r.status, 201)
        self.assertIn("id", r.json)
        self.assertEqual(owner.get("/api/messages").json["total"], 0)

    def test_rate_limit_returns_429(self):
        self.config.rate_limit = 5  # real default
        owner = self.new_client()
        slug = self.signup(owner)["slug"]
        visitor = self.new_client()
        for i in range(5):
            self.assertEqual(self.post_message(visitor, slug, body="msg %d" % i).status, 201)
        r = self.post_message(visitor, slug, body="one too many")
        self.assertEqual(r.status, 429)
        self.assertIsInstance(r.json["detail"], str)
        self.assertIsNotNone(r.header("Retry-After"))
        self.assertEqual(owner.get("/api/messages").json["total"], 5)

    def test_mark_read_and_unread_filter(self):
        owner = self.new_client()
        slug = self.signup(owner)["slug"]
        visitor = self.new_client()
        first = self.post_message(visitor, slug, body="first").json
        self.post_message(visitor, slug, body="second")

        r = owner.patch("/api/messages/%d" % first["id"], {"is_read": True})
        self.assertEqual(r.status, 200)
        self.assertTrue(r.json["is_read"])

        unread = owner.get("/api/messages?unread_only=true").json
        self.assertEqual(unread["total"], 1)
        self.assertEqual(unread["items"][0]["body"], "second")
        self.assertEqual(owner.get("/api/stats?range=all").json["unread_messages"], 1)

        back = owner.patch("/api/messages/%d" % first["id"], {"is_read": False})
        self.assertFalse(back.json["is_read"])
        self.assertEqual(owner.get("/api/messages?unread_only=true").json["total"], 2)

    def test_delete_message(self):
        owner = self.new_client()
        slug = self.signup(owner)["slug"]
        msg = self.post_message(self.new_client(), slug, body="to delete").json
        self.assertEqual(owner.delete("/api/messages/%d" % msg["id"]).status, 204)
        self.assertEqual(owner.get("/api/messages").json["total"], 0)
        self.assertEqual(owner.delete("/api/messages/%d" % msg["id"]).status, 404)

    def test_message_pagination(self):
        owner = self.new_client()
        slug = self.signup(owner)["slug"]
        visitor = self.new_client()
        for i in range(3):
            self.post_message(visitor, slug, body="m%d" % i)
        page = owner.get("/api/messages?limit=2&offset=0").json
        self.assertEqual(page["total"], 3)
        self.assertEqual(len(page["items"]), 2)
        self.assertEqual(len(owner.get("/api/messages?limit=2&offset=2").json["items"]), 1)

    def test_other_user_gets_404_on_my_message(self):
        owner = self.new_client()
        slug = self.signup(owner)["slug"]
        msg = self.post_message(self.new_client(), slug, body="private to owner").json

        intruder = self.new_client()
        self.signup(intruder, email="intruder@example.com")
        self.assertEqual(intruder.get("/api/messages").json["total"], 0)
        self.assertEqual(intruder.patch("/api/messages/%d" % msg["id"], {"is_read": True}).status, 404)
        self.assertEqual(intruder.delete("/api/messages/%d" % msg["id"]).status, 404)
        self.assertEqual(intruder.patch("/api/messages/999999", {"is_read": True}).status, 404)

        self.assertFalse(owner.get("/api/messages").json["items"][0]["is_read"])


class StaticTests(ServerTestCase):
    def setUp(self):
        # Create a web folder plus a secret file outside it to test path traversal.
        self.web_dir = None
        base = tempfile.mkdtemp(prefix="mycard-web-")
        self.addCleanup(shutil.rmtree, base, True)
        self.web_dir = os.path.join(base, "web")
        os.makedirs(os.path.join(self.web_dir, "css"))
        with open(os.path.join(self.web_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write("<html>home</html>")
        with open(os.path.join(self.web_dir, "css", "style.css"), "w", encoding="utf-8") as f:
            f.write("body{}")
        with open(os.path.join(base, "secret.txt"), "w", encoding="utf-8") as f:
            f.write("TOP SECRET")
        super(StaticTests, self).setUp()

    def raw_get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read()
        headers = dict((k.lower(), v) for k, v in resp.getheaders())
        conn.close()
        return resp.status, body, headers

    def test_root_serves_index_html(self):
        status, body, headers = self.raw_get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"home", body)
        self.assertTrue(headers["content-type"].startswith("text/html"))

    def test_css_content_type(self):
        status, body, headers = self.raw_get("/css/style.css")
        self.assertEqual(status, 200)
        self.assertTrue(headers["content-type"].startswith("text/css"))

    def test_path_traversal_is_blocked(self):
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/css/../../secret.txt"):
            status, body, _ = self.raw_get(path)
            self.assertEqual(status, 404, path)
            self.assertNotIn(b"TOP SECRET", body, path)

    def test_missing_static_file_is_404(self):
        self.assertEqual(self.raw_get("/nope.html")[0], 404)

    def test_api_paths_are_not_static(self):
        status, body, _ = self.raw_get("/api/does-not-exist")
        self.assertEqual(status, 404)
        self.assertIn(b"detail", body)


if __name__ == "__main__":
    unittest.main()
