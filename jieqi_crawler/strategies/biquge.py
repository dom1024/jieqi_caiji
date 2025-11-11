# -*- coding: utf-8 -*-
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from ..config import BIQUGE_CATEGORIES, MAX_PAGES
from ..logutil import norm_text
from .base import BaseStrategy

BOOK_HREF = re.compile(r"/book/\d+/?$", re.I)


class BiqugeStrategy(BaseStrategy):
    """
    适配 biquge123 这一类站点的解析策略
    """

    def iter_category_seeds(self):
        # /xuanhuan/, /xuanhuan/2.html ...
        for cat in BIQUGE_CATEGORIES:
            cat = cat.strip().strip('/')
            if not cat:
                continue
            for page in range(1, MAX_PAGES + 1):
                if page == 1:
                    url = f"{self.base_url}/{cat}/"
                else:
                    url = f"{self.base_url}/{cat}/{page}.html"
                yield (cat, page, url)

    def parse_list(self, html: str, base_url: str):
        soup = BeautifulSoup(html, 'lxml')
        books, seen = [], set()
        for a in soup.find_all('a', href=True):
            href = (a['href'] or '').strip()
            if not href:
                continue
            url = urljoin(base_url, href)
            path = (urlparse(url).path or '/').rstrip('/') + '/'
            if not BOOK_HREF.search(path):
                continue
            if url in seen:
                continue
            seen.add(url)
            books.append(('', url))
        return books

    def _meta_content(self, soup: BeautifulSoup, prop: str):
        m = soup.find('meta', attrs={'property': prop}) or soup.find('meta', attrs={'name': prop})
        if m and m.get('content'):
            return norm_text(m['content'])
        return ''

    def _detect_status(self, soup: BeautifulSoup) -> str:
        # 先尝试 og:novel:status
        s = self._meta_content(soup, 'og:novel:status')
        if s:
            s2 = s.strip()
            if '完' in s2:
                return 'finished'
            if '连载' in s2 or '更新' in s2:
                return 'ongoing'
            return s2

        # 再从 #info 文本里找
        info = soup.select_one('div#info') or soup.select_one('div.info') or soup.select_one('#bookinfo')
        txt = ''
        if info:
            txt = info.get_text('\n', strip=True)
        else:
            txt = soup.get_text('\n', strip=True)

        if re.search(r'完结|已完本|已完结', txt):
            return 'finished'
        if re.search(r'连载|更新中', txt):
            return 'ongoing'
        return 'unknown'

    def parse_book(self, html: str, base_url: str):
        soup = BeautifulSoup(html, 'lxml')
        title = self._meta_content(soup, 'og:novel:book_name') or self._meta_content(soup, 'og:title')
        author = self._meta_content(soup, 'og:novel:author')

        if not title:
            for sel in ['div#info > h1', 'div.info > h1', 'h1']:
                n = soup.select_one(sel)
                if n:
                    title = norm_text(n.get_text(strip=True))
                    if title:
                        break

        if not author:
            info = soup.select_one('div#info') or soup.select_one('div.info') or soup.select_one('#bookinfo')
            if info:
                txt = info.get_text('\n', strip=True)
                m = re.search(r'作者[:：]\s*([^\n\r]+)', txt)
                if m:
                    author = norm_text(m.group(1))
            if not author:
                m = re.search(
                    r'作者[:：]\s*([^\s/|·•\-—]+(?:\s*[^\s/|·•\-—]+)?)',
                    soup.get_text(' ', strip=True),
                )
                if m:
                    author = norm_text(m.group(1))

        status = self._detect_status(soup)

        chap_links, seen = [], set()
        containers = soup.select('#list, div#list, div.listmain, dl, ul.chapter, div#chapters, div.booklist')
        if not containers:
            containers = [soup]
        for c in containers:
            for a in c.find_all('a', href=True):
                href = a['href'].strip()
                if not href:
                    continue
                url = urljoin(base_url, href)
                if url in seen:
                    continue
                txt = norm_text(a.get_text(strip=True))
                if not txt:
                    continue
                if any(x in txt for x in ['返回', '目录', '上一', '下一', '上一章', '下一章', '章节目录']):
                    continue
                seen.add(url)
                chap_links.append((txt, url))

        return norm_text(title), norm_text(author), status, chap_links

    def parse_chapter(self, html: str, base_url: str):
        soup = BeautifulSoup(html, 'lxml')
        title = ''
        for sel in ['h1', 'div.bookname > h1', 'div#content > h1', 'div.content > h1']:
            n = soup.select_one(sel)
            if n:
                title = norm_text(n.get_text(strip=True))
                if title:
                    break

        node = soup.select_one('#content') or soup.find('div', id='content')
        if not node:
            for n in soup.find_all('div'):
                idc = (n.get('id') or '').lower()
                cls = ' '.join(n.get('class') or []).lower()
                if 'content' in idc or 'content' in cls:
                    node = n
                    break

        content = ''
        if node:
            for ad in node.find_all(['script', 'style']):
                ad.decompose()
            txt = node.get_text('\n', strip=True)
            txt = re.sub(
                r'(请记住本书首发域名：.*?biquge.*?。手机版阅读网址：.*?$)',
                '',
                txt,
                flags=re.I | re.M,
            )
            content = norm_text(txt)

        return title, content
