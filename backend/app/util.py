"""Shared helpers: errors, responses, time formatting, request validation."""

import calendar
import json
import re
import time
from datetime import datetime, timedelta

DB_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DEFAULT_TITLE = "Merry Christmas"


class ApiError(Exception):
    def __init__(self, status, detail, headers=None):
        Exception.__init__(self, detail)
        self.status = status
        self.detail = detail
        self.headers = list(headers or [])


class Response(object):
    def __init__(self, status=200, body=None, headers=None):
        self.status = status
        self.body = body  # bytes or None
        self.headers = list(headers or [])  # list of (name, value); Set-Cookie may repeat


def json_response(status, data, headers=None):
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    hdrs = [("Content-Type", "application/json; charset=utf-8")]
    hdrs.extend(headers or [])
    return Response(status, body, hdrs)


# ---- time ----
# All stored times are UTC, formatted like "2026-12-11T06:00:00+00:00".
# Same format everywhere, so plain string comparison orders them correctly.

def utc_str(epoch=None):
    if epoch is None:
        epoch = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(epoch))


def parse_db_time(value):
    return calendar.timegm(time.strptime(value[:19], DB_TIME_FORMAT))


def local_date_of(value):
    return time.strftime("%Y-%m-%d", time.localtime(parse_db_time(value)))


def range_start(range_name):
    """UTC cutoff string for a stats range, or None for 'all'.

    'today' starts at local midnight today. '7d' starts at local midnight six days ago
    (seven calendar days including today).
    """
    if range_name == "all":
        return None
    t = time.localtime()
    days_back = 0 if range_name == "today" else 6
    midnight = time.mktime((t.tm_year, t.tm_mon, t.tm_mday - days_back, 0, 0, 0, 0, 0, -1))
    return utc_str(midnight)


def local_midnight_days(range_name):
    """Local dates (YYYY-MM-DD) covered by a range, used to fill empty days."""
    n = 1 if range_name == "today" else 7
    t = time.localtime()
    start = datetime(t.tm_year, t.tm_mon, t.tm_mday) - timedelta(days=n - 1)
    return [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n)]


def seconds_ago_str(seconds):
    return utc_str(time.time() - seconds)


def days_from_now_str(days):
    return utc_str(time.time() + days * 86400)


# ---- request parsing ----

def parse_json_body(raw):
    if not raw:
        raise ApiError(422, "요청 본문(JSON)이 필요합니다.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ApiError(422, "잘못된 JSON 형식입니다.")
    if not isinstance(data, dict):
        raise ApiError(422, "JSON 객체를 보내 주세요.")
    return data


def opt_str(data, key, max_len, default=None):
    """Read a string field. default=None means the field is required."""
    value = data.get(key)
    if value is None:
        if default is None:
            raise ApiError(422, "%s 값이 필요합니다." % key)
        return default
    if not isinstance(value, str):
        raise ApiError(422, "%s는 문자열이어야 합니다." % key)
    if len(value) > max_len:
        raise ApiError(422, "%s는 최대 %d자입니다." % (key, max_len))
    return value


def query_int(query, name, default, low, high):
    raw = query_first(query, name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ApiError(422, "%s는 정수여야 합니다." % name)
    if value < low or value > high:
        raise ApiError(422, "%s 값은 %d~%d 사이여야 합니다." % (name, low, high))
    return value


def query_first(query, name):
    values = query.get(name)
    return values[0] if values else None
