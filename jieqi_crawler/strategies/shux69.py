# -*- coding: utf-8 -*-
"""
69shux 风格站点策略（占位版）
目前 69shux 被 Cloudflare 压得很严，这里只是保留结构，方便以后扩展。
"""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..config import MAX_PAGES, CLASS_IDS
from ..logutil import norm_text
from .base import BaseStrategy


class Shux69Strategy(BaseStrategy):
    """
    69shux: /novels/class/{cid}_{page}.html 这类结构
    目前仅做基础结构，CF 挡住的情况下本策略也用不上。
    """

    def iter_category_seeds(self):
        if not CLASS_IDS:
            return
        for cid in CLASS_IDS:
            for page in range(1, MAX_PAGES + 1):
                url = f"{self.base_url}/novels/class/{cid}_{page}.html"
                yield (cid, page, url)

    def parse_list(self, html: str, base_url: str):
        soup = BeautifulSoup(html, 'lxml')
        books = []
        seen = set()
        # 69shux 列表 DOM 结构你以后可以再微调，这里先做基本的
        for a in soup.find_all('a', href=True):
            href = (a['href'] or '').strip()
            if not href:
                continue
            if not re.search(r'/novel/\d+\.html$', href):
                continue
            url = urljoin(base_url, href)
            if url in seen:
                continue
            seen.add(url)
            books.append(('', url))
        return books

    def parse_book(self, html: str, base_url: str):
        soup = BeautifulSoup(html, 'lxml')
        # 这些选择器以后按实际结构再调整
        h1 = soup.find('h1')
        title = norm_text(h1.get_text(strip=True)) if h1 else ''
        author = ''
        info = soup.find(class_='info') or soup.find(id='info')
        if info:
            txt = info.get_text('\n', strip=True)
            m = re.search(r'作者[:：]\s*([^\n\r]+)', txt)
            if m:
                author = norm_text(m.group(1))
        status = 'unknown'
        txt_all = soup.get_text('\n', strip=True)
        if re.search(r'完结|已完本|已完结', txt_all):
            status = 'finished'
        elif re.search(r'连载|更新中', txt_all):
            status = 'ongoing'

        chap_links, seen = [], set()
        for a in soup.find_all('a', href=True):
            href = (a['href'] or '').strip()
            if not href:
                continue
            if not re.search(r'/novel/\d+/\d+\.html$', href):
                continue
            url = urljoin(base_url, href)
            if url in seen:
                continue
            seen.add(url)
            name = norm_text(a.get_text(strip=True))
            if not name:
                continue
            chap_links.append((name, url))

        return title, author, status, chap_links

    def parse_chapter(self, html: str, base_url: str):
        soup = BeautifulSoup(html, 'lxml')
        h1 = soup.find('h1')
        title = norm_text(h1.get_text(strip=True)) if h1 else ''
        node = soup.find(id='content') or soup.find(class_='content')
        content = ''
        if node:
            for ad in node.find_all(['script', 'style']):
                ad.decompose()
            content = norm_text(node.get_text('\n', strip=True))
        return title, content
