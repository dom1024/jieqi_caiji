# -*- coding: utf-8 -*-
"""
主流程：保留原 v1.7.0 逻辑 + 多站点策略 + 完本过滤
"""

import os
from concurrent.futures import ThreadPoolExecutor, as_completed

from .config import (
    BASE_URL,
    SITE_KIND,
    STOP_EMPTY_PAGES,
    BOOK_WORKERS,
    CHAP_WORKERS,
    TXT_ROOT,
    ONLY_FINISHED,
    DEBUG,
)
from .logutil import log, ensure_dir, dump_debug
from .http_client import http_get
from .db import (
    db_connection,
    ensure_idx_name_author,
    create_unique_index_article_order,
    get_existing_chapter_orders,
    ensure_chapter_row,
    update_chapter_size,
    fetch_article_record,
    upsert_article,
)
from .strategies import get_strategy


def save_chapter_txt(article_id, cid, title, content):
    art_dir = os.path.join(TXT_ROOT, str(article_id // 1000), str(article_id))
    ensure_dir(art_dir)
    path = os.path.join(art_dir, f"{int(cid)}.txt")
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write((title or '').strip() + '\n\n')
        f.write((content or '').rstrip() + '\n')
    return path


def crawl_chapters_for_book(aid, chap_links, strategy):
    """
    aid: articleid
    chap_links: [(name, url), ...]
    strategy: 用于解析章节内容
    """
    # 取已有章节 order，做断点续传
    with db_connection() as conn:
        existed = get_existing_chapter_orders(conn, aid)

    total = len(chap_links)
    ok = skip = err = 0
    if DEBUG:
        log('CHAP-START', f'aid={aid} total={total} existed={len(existed)}')

    def task(idx, pair):
        chap_name, chap_url = pair
        order = idx + 1

        # 已存在的章节：静默跳过，不再打印 CHAP-SKIP URL
        if order in existed:
            return ('SKIP', order, None, None)

        html, real = http_get(chap_url)
        t2, content = strategy.parse_chapter(html, real)
        title = t2 or chap_name or f"第{order}章"

        # 先确保 chapter 行存在，拿 cid
        with db_connection() as c2:
            cid = ensure_chapter_row(c2, aid, order, title, real)
        if not cid:
            raise RuntimeError(f'cid missing aid={aid} order={order}')

        # 落盘
        txt_path = save_chapter_txt(aid, cid, title, content)
        size_bytes = len((title + '\n\n' + content).encode('utf-8'))

        # 回填 size / lastupdate
        with db_connection() as c3:
            update_chapter_size(c3, cid, size_bytes)

        if DEBUG:
            log('CHAP-OK', f'aid={aid} order={order} cid={cid} size={size_bytes} path={txt_path}')
        return ('OK', order, cid, txt_path)

    with ThreadPoolExecutor(max_workers=CHAP_WORKERS) as pool:
        futs = [pool.submit(task, i, p) for i, p in enumerate(chap_links)]
        for fu in as_completed(futs):
            try:
                tag, order, _, _ = fu.result()
                if tag == 'OK':
                    ok += 1
                elif tag == 'SKIP':
                    skip += 1
            except KeyboardInterrupt:
                raise
            except Exception as e:
                err += 1
                log('CHAP-ERR', f'aid={aid} err={type(e).__name__}: {e}')

    if DEBUG:
        # 这里有 skip 汇总，不再逐条打印 URL
        log('CHAP-DONE', f'aid={aid} ok={ok} skip={skip} err={err} total={total}')


def crawl_book(strategy, book_pair):
    """
    book_pair: (title?, url)  —— title 一般是空，占位用
    """
    _, book_url = book_pair
    html, real = http_get(book_url)
    name, author, status, chap_links = strategy.parse_book(html, real)
    log('BOOK', f'{name}/{author} status={status} url={real}')
    if not name or not author:
        log('BOOK-WARN', f'skip(no name/author) {real}')
        return

    # 完本过滤逻辑：
    #   - ONLY_FINISHED=1 时：
    #       * 若库中没有记录，且 status != finished，则整本跳过
    #       * 若库中已有记录（不管 fullflag），则按库为主继续（方便你以后手工改状态）
    with db_connection() as conn:
        existing = fetch_article_record(conn, name, author)

    finished_by_status = strategy.is_finished_status(status)

    if ONLY_FINISHED and (not existing) and (not finished_by_status):
        log('BOOK-SKIP', f'unfinished skip ONLY_FINISHED=1 {name}/{author} {real}')
        return

    with db_connection() as conn:
        aid = upsert_article(conn, name, author, finished_by_status)
    if not aid:
        log('BOOK-ERR', f'get aid fail {name}/{author} {real}')
        return

    log('BOOK-AID', f'{name}/{author} aid={aid}')
    log('CHAPS', f'count={len(chap_links)} {real}')
    if chap_links:
        crawl_chapters_for_book(aid, chap_links, strategy)


def crawl_category(strategy):
    """
    对当前 strategy 遍历它的分类页种子
    """
    last_cat = None
    empty_in_a_row = 0
    finished_cats = set()   # 某个分类连续空页达到阈值后，以后该分类的种子直接跳过

    for cat_key, page, url in strategy.iter_category_seeds():
        if cat_key in finished_cats:
            # 该分类已经判定“后面没必要再请求了”，直接跳过
            continue

        if last_cat is None or cat_key != last_cat:
            # 切换到新分类，重置连续空页计数
            empty_in_a_row = 0
            last_cat = cat_key

        log('SEED', url)
        try:
            html, real = http_get(url)
        except Exception as e:
            log('HTTP', f'ERR {type(e).__name__}: {e} {url}')
            continue

        books = strategy.parse_list(html, real)
        log('LIST', f'LIST found={len(books)} url={url}')

        if DEBUG and not books:
            dump_debug(f'list_empty_{cat_key}_{page}.html', html)

        if not books:
            empty_in_a_row += 1
            if empty_in_a_row >= STOP_EMPTY_PAGES:
                # 该分类连续 N 页空，标记为结束
                finished_cats.add(cat_key)
            continue

        empty_in_a_row = 0

        if BOOK_WORKERS > 1:
            with ThreadPoolExecutor(max_workers=BOOK_WORKERS) as pool:
                futs = [pool.submit(crawl_book, strategy, b) for b in books]
                for fu in as_completed(futs):
                    try:
                        fu.result()
                    except KeyboardInterrupt:
                        raise
                    except Exception as e:
                        log('BOOK-ERR', f'{type(e).__name__}: {e}')
        else:
            for b in books:
                crawl_book(strategy, b)


def main():
    from . import VERSION
    log('BOOT', f'{VERSION} BASE={BASE_URL} SITE_KIND={SITE_KIND}')

    strategy = get_strategy(SITE_KIND, BASE_URL)

    # 预热一次连接 & 建索引
    with db_connection() as conn:
        host = getattr(conn, "host", None) or "localhost"
        port = getattr(conn, "port", None) or 0
        dbname = getattr(conn, "db", None)
        if isinstance(dbname, (bytes, bytearray)):
            dbname = dbname.decode(errors="ignore")
        log('DB', f'connected {host}:{port}/{dbname}')

        ensure_idx_name_author(conn)
        create_unique_index_article_order(conn)

    # 开始爬
    crawl_category(strategy)
