"""JSON API routes. Paths and response shapes follow the project API contract."""

import re
import secrets
import sqlite3
import traceback
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs

from .db import connect
from .security import hash_ip, hash_password, new_session_token, new_visitor_id, verify_password
from .util import (
    DEFAULT_TITLE, EMAIL_RE, ApiError, Response, days_from_now_str, json_response, local_date_of,
    local_midnight_days, opt_str, parse_json_body, query_first, query_int, range_start,
    seconds_ago_str, utc_str,
)

SESSION_COOKIE = "session"
VISITOR_COOKIE = "vid"
SESSION_DAYS = 30
VISITOR_MAX_AGE = 60 * 60 * 24 * 365
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_DUMMY_HASH = hash_password("dummy-password-for-timing")


class Request(object):
    """Parsed request handed to route handlers."""

    def __init__(self, method, path, query, headers, body, cookies, ip, config):
        self.method = method
        self.path = path
        self.query = query        # dict: name -> list of values
        self.headers = headers    # dict with lowercase names
        self.body = body          # bytes
        self.cookies = cookies    # dict
        self.ip = ip
        self.config = config
        self.db = None


def parse_cookie_header(header):
    jar = SimpleCookie()
    try:
        jar.load(header or "")
    except CookieError:
        return {}
    return dict((key, morsel.value) for key, morsel in jar.items())


def build_cookie(name, value, max_age, clear=False):
    """Set-Cookie value with HttpOnly, Path=/ and SameSite=Lax."""
    jar = SimpleCookie()
    jar[name] = value
    morsel = jar[name]
    morsel["path"] = "/"
    morsel["httponly"] = True
    if clear:
        morsel["max-age"] = 0
        morsel["expires"] = "Thu, 01 Jan 1970 00:00:00 GMT"
    else:
        morsel["max-age"] = max_age
    return morsel.OutputString() + "; SameSite=Lax"


def _account_out(row):
    return {"id": row["id"], "email": row["email"], "slug": row["slug"]}


def _card_id_of(user):
    if user["card_id"] is None:
        raise ApiError(404, "카드를 찾을 수 없습니다.")
    return user["card_id"]


def current_user(req):
    token = req.cookies.get(SESSION_COOKIE)
    if not token:
        raise ApiError(401, "로그인이 필요합니다.")
    row = req.db.execute(
        """
        SELECT u.id, u.email, u.card_id, c.slug
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        LEFT JOIN cards c ON c.id = u.card_id
        WHERE s.token = ? AND s.expires_at > ?
        """,
        (token, utc_str()),
    ).fetchone()
    if row is None:
        raise ApiError(401, "로그인이 필요합니다.")
    return row


def _range_param(req):
    value = query_first(req.query, "range") or "7d"
    if value not in ("today", "7d", "all"):
        raise ApiError(422, "range는 today, 7d, all 중 하나여야 합니다.")
    return value


def _since_clause(start):
    if start is None:
        return "", ()
    return " AND created_at >= ?", (start,)


# ---- auth ----

def register(req):
    data = parse_json_body(req.body)
    email = opt_str(data, "email", 254).strip().lower()
    if not EMAIL_RE.match(email):
        raise ApiError(422, "이메일 형식이 올바르지 않습니다.")
    password = opt_str(data, "password", 128)
    if len(password) < 8:
        raise ApiError(422, "비밀번호는 8자 이상이어야 합니다.")
    title = (opt_str(data, "title", 100, "") or "").strip() or DEFAULT_TITLE

    db = req.db
    if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise ApiError(409, "이미 가입된 이메일입니다.")

    now = utc_str()
    slug = _new_slug(db)
    try:
        cur = db.execute(
            "INSERT INTO users (email, password_hash, card_id, created_at) VALUES (?, ?, NULL, ?)",
            (email, hash_password(password), now),
        )
        user_id = cur.lastrowid
        cur = db.execute(
            "INSERT INTO cards (user_id, slug, title, body, signature, updated_at) "
            "VALUES (?, ?, ?, '', '', ?)",
            (user_id, slug, title, now),
        )
        db.execute("UPDATE users SET card_id = ? WHERE id = ?", (cur.lastrowid, user_id))
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        raise ApiError(409, "이미 가입된 이메일입니다.")
    return json_response(201, {"id": user_id, "email": email, "slug": slug})


def _new_slug(db):
    for _ in range(20):
        slug = secrets.token_hex(4)
        if db.execute("SELECT 1 FROM cards WHERE slug = ?", (slug,)).fetchone() is None:
            return slug
    raise RuntimeError("slug generation failed")


def login(req):
    data = parse_json_body(req.body)
    email = opt_str(data, "email", 254).strip().lower()
    password = opt_str(data, "password", 128)
    row = req.db.execute(
        """
        SELECT u.id, u.email, u.password_hash, c.slug
        FROM users u LEFT JOIN cards c ON c.id = u.card_id
        WHERE u.email = ?
        """,
        (email,),
    ).fetchone()
    bad = ApiError(401, "이메일 또는 비밀번호가 올바르지 않습니다.")
    if row is None:
        verify_password(password, _DUMMY_HASH)  # keep timing similar
        raise bad
    if not verify_password(password, row["password_hash"]):
        raise bad

    token = new_session_token()
    now = utc_str()
    req.db.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, row["id"], now, days_from_now_str(SESSION_DAYS)),
    )
    req.db.commit()
    cookie = build_cookie(SESSION_COOKIE, token, SESSION_DAYS * 86400)
    return json_response(200, _account_out(row), [("Set-Cookie", cookie)])


def logout(req):
    token = req.cookies.get(SESSION_COOKIE)
    if token:
        req.db.execute("DELETE FROM sessions WHERE token = ?", (token,))
        req.db.commit()
    cookie = build_cookie(SESSION_COOKIE, "", 0, clear=True)
    return _no_content([("Set-Cookie", cookie)])


def me(req):
    return json_response(200, _account_out(current_user(req)))


# ---- owner card ----

def _card_out(row):
    return {
        "slug": row["slug"], "title": row["title"], "body": row["body"],
        "signature": row["signature"], "updated_at": row["updated_at"],
    }


def _owner_card_row(req, user):
    row = req.db.execute(
        "SELECT slug, title, body, signature, updated_at FROM cards WHERE id = ?",
        (_card_id_of(user),),
    ).fetchone()
    if row is None:
        raise ApiError(404, "카드를 찾을 수 없습니다.")
    return row


def get_card(req):
    user = current_user(req)
    return json_response(200, _card_out(_owner_card_row(req, user)))


def put_card(req):
    user = current_user(req)
    data = parse_json_body(req.body)
    title = opt_str(data, "title", 100)
    body = opt_str(data, "body", 2000, "")
    signature = opt_str(data, "signature", 50, "")
    _owner_card_row(req, user)  # 404 if missing
    req.db.execute(
        "UPDATE cards SET title = ?, body = ?, signature = ?, updated_at = ? WHERE id = ?",
        (title, body, signature, utc_str(), _card_id_of(user)),
    )
    req.db.commit()
    return json_response(200, _card_out(_owner_card_row(req, user)))


# ---- public card and messages ----

def _find_card(req, slug):
    row = req.db.execute(
        "SELECT id, title, body, signature FROM cards WHERE slug = ?", (slug,)
    ).fetchone()
    if row is None:
        raise ApiError(404, "카드를 찾을 수 없습니다.")
    return row


def view_card(req, slug):
    card = _find_card(req, slug)
    vid = req.cookies.get(VISITOR_COOKIE)
    new_visitor = not (vid and _UUID_RE.match(vid))
    if new_visitor:
        vid = new_visitor_id()

    referrer = req.headers.get("referer")
    user_agent = req.headers.get("user-agent")
    req.db.execute(
        "INSERT INTO visits (card_id, visitor_id, referrer, user_agent, ip_hash, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            card["id"], vid,
            referrer[:500] if referrer else None,
            user_agent[:300] if user_agent else None,
            hash_ip(req.ip, req.config.ip_secret),
            utc_str(),
        ),
    )
    req.db.commit()

    headers = []
    if new_visitor:
        headers.append(("Set-Cookie", build_cookie(VISITOR_COOKIE, vid, VISITOR_MAX_AGE)))
    return json_response(
        200,
        {"title": card["title"], "body": card["body"], "signature": card["signature"]},
        headers,
    )


def post_message(req, slug):
    card = _find_card(req, slug)
    data = parse_json_body(req.body)
    name = (opt_str(data, "name", 30, "") or "").strip()
    body = opt_str(data, "body", 1000)
    text = body.strip()
    if not 1 <= len(text) <= 200:
        raise ApiError(422, "메시지는 1~200자로 입력해 주세요.")
    honeypot = (opt_str(data, "website", 500, "") or "").strip()

    now = utc_str()
    if honeypot:
        # Looks successful to bots, stores nothing.
        return json_response(201, {"id": 0, "created_at": now})

    config = req.config
    ip_hash = hash_ip(req.ip, config.ip_secret)
    recent = req.db.execute(
        "SELECT COUNT(*) FROM messages WHERE ip_hash = ? AND created_at >= ?",
        (ip_hash, seconds_ago_str(config.rate_window)),
    ).fetchone()[0]
    if recent >= config.rate_limit:
        raise ApiError(
            429,
            "메시지를 너무 자주 보내고 있습니다. 잠시 후 다시 시도해 주세요.",
            [("Retry-After", str(config.rate_window))],
        )

    cur = req.db.execute(
        "INSERT INTO messages (card_id, name, body, is_read, ip_hash, created_at) "
        "VALUES (?, ?, ?, 0, ?, ?)",
        (card["id"], name, text, ip_hash, now),
    )
    req.db.commit()
    return json_response(201, {"id": cur.lastrowid, "created_at": now})


# ---- dashboard ----

def stats(req):
    user = current_user(req)
    card_id = _card_id_of(user)
    range_name = _range_param(req)
    start = range_start(range_name)
    clause, params = _since_clause(start)

    visit_rows = req.db.execute(
        "SELECT created_at, visitor_id FROM visits WHERE card_id = ?" + clause,
        (card_id,) + params,
    ).fetchall()
    new_messages = req.db.execute(
        "SELECT COUNT(*) FROM messages WHERE card_id = ?" + clause, (card_id,) + params
    ).fetchone()[0]
    unread_messages = req.db.execute(
        "SELECT COUNT(*) FROM messages WHERE card_id = ? AND is_read = 0", (card_id,)
    ).fetchone()[0]

    buckets = {}
    for row in visit_rows:
        bucket = buckets.setdefault(local_date_of(row["created_at"]), [0, set()])
        bucket[0] += 1
        bucket[1].add(row["visitor_id"])
    if range_name != "all":
        for day in local_midnight_days(range_name):
            buckets.setdefault(day, [0, set()])

    daily = [
        {"date": day, "visits": b[0], "unique_visitors": len(b[1])}
        for day, b in sorted(buckets.items())
    ]
    return json_response(200, {
        "total_visits": len(visit_rows),
        "unique_visitors": len(set(r["visitor_id"] for r in visit_rows)),
        "new_messages": new_messages,
        "unread_messages": unread_messages,
        "daily": daily,
    })


def list_visits(req):
    user = current_user(req)
    card_id = _card_id_of(user)
    clause, params = _since_clause(range_start(_range_param(req)))
    limit = query_int(req.query, "limit", 50, 1, 200)
    offset = query_int(req.query, "offset", 0, 0, 10 ** 9)

    total = req.db.execute(
        "SELECT COUNT(*) FROM visits WHERE card_id = ?" + clause, (card_id,) + params
    ).fetchone()[0]
    rows = req.db.execute(
        "SELECT id, visitor_id, referrer, user_agent, created_at FROM visits WHERE card_id = ?"
        + clause + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (card_id,) + params + (limit, offset),
    ).fetchall()
    items = [
        {
            "id": r["id"],
            "visitor_id": r["visitor_id"][:8],
            "referrer": r["referrer"],
            "user_agent": r["user_agent"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    return json_response(200, {"items": items, "total": total})


def _bool_param(req, name):
    raw = (query_first(req.query, name) or "").lower()
    if raw in ("", "false", "0"):
        return False
    if raw in ("true", "1"):
        return True
    raise ApiError(422, "%s는 true 또는 false여야 합니다." % name)


def _message_out(row):
    return {
        "id": row["id"], "name": row["name"], "body": row["body"],
        "is_read": bool(row["is_read"]), "created_at": row["created_at"],
    }


def list_messages(req):
    user = current_user(req)
    card_id = _card_id_of(user)
    unread_only = _bool_param(req, "unread_only")
    limit = query_int(req.query, "limit", 50, 1, 200)
    offset = query_int(req.query, "offset", 0, 0, 10 ** 9)
    where = "card_id = ?" + (" AND is_read = 0" if unread_only else "")

    total = req.db.execute("SELECT COUNT(*) FROM messages WHERE " + where, (card_id,)).fetchone()[0]
    rows = req.db.execute(
        "SELECT id, name, body, is_read, created_at FROM messages WHERE " + where
        + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (card_id, limit, offset),
    ).fetchall()
    return json_response(200, {"items": [_message_out(r) for r in rows], "total": total})


def _own_message(req, user, message_id):
    """Message row only if it belongs to the logged-in user's card; otherwise 404."""
    row = req.db.execute(
        "SELECT id, name, body, is_read, created_at FROM messages WHERE id = ? AND card_id = ?",
        (message_id, _card_id_of(user)),
    ).fetchone()
    if row is None:
        raise ApiError(404, "메시지를 찾을 수 없습니다.")
    return row


def patch_message(req, raw_id):
    message_id = int(raw_id)
    user = current_user(req)
    _own_message(req, user, message_id)
    data = parse_json_body(req.body)
    is_read = data.get("is_read")
    if not isinstance(is_read, bool):
        raise ApiError(422, "is_read는 true 또는 false여야 합니다.")
    req.db.execute("UPDATE messages SET is_read = ? WHERE id = ?", (1 if is_read else 0, message_id))
    req.db.commit()
    return json_response(200, _message_out(_own_message(req, user, message_id)))


def delete_message(req, raw_id):
    message_id = int(raw_id)
    user = current_user(req)
    _own_message(req, user, message_id)
    req.db.execute("DELETE FROM messages WHERE id = ?", (message_id,))
    req.db.commit()
    return _no_content()


def _no_content(headers=None):
    return Response(204, None, headers)


# ---- routing ----

_ID = r"([0-9]+)"
_SLUG = r"([A-Za-z0-9_-]+)"
ROUTES = [
    ("POST", r"^/api/auth/register$", register),
    ("POST", r"^/api/auth/login$", login),
    ("POST", r"^/api/auth/logout$", logout),
    ("GET", r"^/api/auth/me$", me),
    ("GET", r"^/api/card$", get_card),
    ("PUT", r"^/api/card$", put_card),
    ("GET", r"^/api/c/" + _SLUG + r"$", view_card),
    ("POST", r"^/api/c/" + _SLUG + r"/messages$", post_message),
    ("GET", r"^/api/stats$", stats),
    ("GET", r"^/api/visits$", list_visits),
    ("GET", r"^/api/messages$", list_messages),
    ("PATCH", r"^/api/messages/" + _ID + r"$", patch_message),
    ("DELETE", r"^/api/messages/" + _ID + r"$", delete_message),
]


def _dispatch(req):
    path_matched = False
    for method, pattern, handler in ROUTES:
        match = re.match(pattern, req.path)
        if not match:
            continue
        path_matched = True
        if method != req.method:
            continue
        return handler(req, *match.groups())
    if path_matched:
        raise ApiError(405, "허용되지 않는 메서드입니다.")
    raise ApiError(404, "찾을 수 없습니다.")


def handle(req):
    """Run one API request and return a Response. Opens and closes its own DB connection."""
    req.db = connect(req.config.db_path)
    try:
        return _dispatch(req)
    except ApiError as err:
        return json_response(err.status, {"detail": err.detail}, err.headers)
    except Exception:
        traceback.print_exc()
        return json_response(500, {"detail": "서버 오류가 발생했습니다."})
    finally:
        req.db.close()
