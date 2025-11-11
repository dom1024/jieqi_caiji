# -*- coding: utf-8 -*-
from .base import BaseStrategy, detect_site_kind_from_base
from .biquge import BiqugeStrategy
from .shux69 import Shux69Strategy


def get_strategy(kind: str, base_url: str) -> BaseStrategy:
    k = (kind or 'auto').lower()
    if k == 'auto':
        k = detect_site_kind_from_base(base_url)

    if k == '69shux':
        return Shux69Strategy(base_url)
    # 默认 biquge 系
    return BiqugeStrategy(base_url)
