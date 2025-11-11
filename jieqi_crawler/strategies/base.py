# -*- coding: utf-8 -*-
from abc import ABC, abstractmethod
from urllib.parse import urlparse


class BaseStrategy(ABC):
    """
    不同站点风格的抽象基类：
      - 构造分类页种子 URL
      - 解析列表页 -> 书链接
      - 解析书页 -> (书名, 作者, 状态, 章节列表)
      - 解析章节页 -> (章节名, 正文)
    """

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip('/')

    @abstractmethod
    def iter_category_seeds(self):
        """yield (category_key, page_index, url)"""
        raise NotImplementedError

    @abstractmethod
    def parse_list(self, html: str, base_url: str):
        """返回 [(book_title?, book_url), ...]"""
        raise NotImplementedError

    @abstractmethod
    def parse_book(self, html: str, base_url: str):
        """
        返回: (title, author, status, chap_links)
        status: 'finished' / 'ongoing' / 'unknown'
        chap_links: [(chapter_title, chapter_url), ...]
        """
        raise NotImplementedError

    @abstractmethod
    def parse_chapter(self, html: str, base_url: str):
        """返回: (chapter_title, content)"""
        raise NotImplementedError

    def is_finished_status(self, status: str) -> bool:
        s = (status or '').lower()
        return s in ('finished', 'end', 'completed', '完结', '已完本')


def detect_site_kind_from_base(base_url: str) -> str:
    host = urlparse(base_url).netloc.lower()
    if '69shux' in host or '69shu' in host:
        return '69shux'
    # 默认按 biquge 系处理
    return 'biquge'
