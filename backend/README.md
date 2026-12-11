# myCard backend

Standard-library-only Python server for the online Christmas card app.
No packages to install. Works on **Python 3.6+** (tested on 3.6.6 32-bit).

## Run

From the `backend` folder:

```bash
python -m app.main
```

Open http://127.0.0.1:8000/ . The API is under `/api`. Files in `../web` are served at `/`.

Environment variables (all optional):

| Variable | Default | Purpose |
| --- | --- | --- |
| `PORT` | `8000` | HTTP port |
| `HOST` | `127.0.0.1` | Bind address (use `0.0.0.0` to allow other devices on the LAN) |
| `MYCARD_DB_PATH` | `backend/data/mycard.db` | SQLite file. The folder is created automatically. |
| `MYCARD_IP_SECRET` | `dev-only-change-me` | Key for hashing client IPs. Set a real value outside development. |

Example (Windows PowerShell):

```powershell
cd D:\myAI\myCard\backend
$env:PORT = "8765"; python -m app.main
```

## Test

```bash
cd backend
python -m unittest discover -s tests -v
```

The tests start a real server on a random port with a temporary database, so they do not touch `data/`.

## Layout

```
app/main.py     HTTP server (ThreadingMixIn + HTTPServer), Config, entry point
app/api.py      JSON routes, cookies, validation, business logic
app/web.py      static file serving for ../web (path traversal blocked)
app/db.py       sqlite3 connection and schema
app/security.py PBKDF2-SHA256 password hashing, IP hashing, random tokens
app/util.py     errors, responses, UTC time helpers, request field checks
tests/test_api.py  unittest suite (31 tests)
```

## Notes

- Passwords: `pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>` (100,000 iterations, random 16-byte salt).
- Sessions: random token stored in the `sessions` table, sent as HttpOnly cookie `session`
  (Path=/, SameSite=Lax, 30 days). The `Secure` flag is not set so local HTTP works. Enable it behind HTTPS.
- Visitors get the HttpOnly cookie `vid` (random UUID, 1 year). Raw IPs are never stored, only an HMAC-SHA256 hash.
- Message spam: 5 stored messages per IP hash per 60 seconds, otherwise 429. A filled `website`
  honeypot field gets 201 and is not stored.
- Times are UTC ISO 8601. `range=today` starts at the server's local midnight. `range=7d` covers the
  last 7 calendar days including today.
- Behind a reverse proxy, every client looks like the proxy's IP. Proxy-header handling is not implemented.
- The server is for development. It uses Python's `http.server`, not a production WSGI/ASGI stack.
