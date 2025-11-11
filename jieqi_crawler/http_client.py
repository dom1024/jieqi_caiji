# -*- coding: utf-8 -*-
import re
import time

import requests
from urllib3.util.retry import Retry
from requests.adapters import HTTPAdapter

from .config import BASE_URL, FORCE_ENCODING, DEBUG
from .logutil import log

_sess = None

_UA_LIST = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
]

_META_CHS_RE = re.compile(
    br'(?i)<meta[^>]+charset\s*=\s*["\']?\s*([a-z0-9\-_]+)\s*["\']?', re.S
)
_META_CT_RE = re.compile(
    br'(?i)<meta[^>]+http-equiv\s*=\s*["\']?content-type["\']?[^>]*content\s*=\s*["\'][^"\']*charset\s*=\s*([a-z0-9\-_]+)[^"\']*["\']',  # noqa:E501
    re.S
)


def build_headers(url: str):
    return {
        "User-Agent": _UA_LIST[int(time.time()) % len(_UA_LIST)],
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Referer": BASE_URL,
        "Cache-Control": "no-cache",
    }


def _unify_codec(enc: str) -> str:
    if not enc:
        return 'utf-8'
    enc = enc.lower()
    if enc in ('gbk', 'gb2312', 'gb-2312', 'gb_2312', 'x-gbk'):
        return 'gb18030'
    if enc in ('ansi', 'windows-1252'):
        return 'utf-8'
    return enc


def sniff_charset(resp: requests.Response, raw: bytes) -> str:
    if FORCE_ENCODING:
        return _unify_codec(FORCE_ENCODING)

    ct = resp.headers.get('Content-Type', '')
    m = re.search(r'charset=([^\s;]+)', ct, re.I)
    if m:
        return _unify_codec(m.group(1))

    head = raw[:8192]
    m = _META_CHS_RE.search(head) or _META_CT_RE.search(head)
    if m:
        try:
            return _unify_codec(m.group(1).decode('ascii', 'ignore'))
        except Exception:
            pass

    app = getattr(resp, 'apparent_encoding', None)
    if app:
        return _unify_codec(app)
    return 'utf-8'


def get_sess() -> requests.Session:
    global _sess
    if _sess is not None:
        return _sess
    s = requests.Session()
    retry = Retry(
        total=3,
        connect=3,
        read=3,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=frozenset(['GET', 'HEAD']),
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=64, pool_maxsize=64)
    s.mount('http://', adapter)
    s.mount('https://', adapter)
    _sess = s
    return _sess


def http_get(url: str, retry: int = 3, sleep: float = 1.2):
    last = None
    for i in range(retry):
        try:
            r = get_sess().get(url, headers=build_headers(url), timeout=20)
            status = getattr(r, "status_code", 200)
            if status >= 400:
                raise requests.HTTPError(f"{status} {url}")
            raw = r.content or b''
            enc = sniff_charset(r, raw)
            text = raw.decode(enc, errors='replace')
            if DEBUG:
                log('HTTP', f'{status} {len(text)}B {url} (enc={enc})')
            return text, r.url
        except Exception as e:
            last = e
            log('HTTP', f'ERR {type(e).__name__}: {e} {url}')
            time.sleep(sleep * (i + 1))
    if last:
        raise last
    raise RuntimeError(f'HTTP FAIL {url}')
