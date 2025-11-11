# -*- coding: utf-8 -*-
import json
import os
import re
import unicodedata

from .config import DEBUG


def log(tag, msg):
    print(json.dumps({"tag": tag, "msg": msg}, ensure_ascii=False), flush=True)


def ensure_dir(p):
    os.makedirs(p, exist_ok=True)


def dump_debug(name, html):
    ensure_dir('debug')
    path = os.path.join('debug', name)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(html)
    log('DUMP', path)


def norm_text(s: str) -> str:
    if not s:
        return ''
    s = s.replace('\u200b', '').replace('\ufeff', '')
    s = re.sub(r'[ \t\r\f\v]+', ' ', s)
    return unicodedata.normalize('NFC', s.strip())
