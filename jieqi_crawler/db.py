# -*- coding: utf-8 -*-
import atexit
import threading
import time
from queue import Queue, Empty

import pymysql

from .config import (
    DBCFG,
    MYSQL_POOL_MAX,
    MYSQL_POOL_TIMEOUT,
    MYSQL_FORCE_TCP,
    MYSQL_UNIX_SOCKET,
)
from .logutil import log
from .config import DEBUG


# ---------------- 连接选择（UNIX 优先，支持强制 TCP） ----------------

def _unix_sock_available():
    try:
        return (not MYSQL_FORCE_TCP) and MYSQL_UNIX_SOCKET and \
            os.path.exists(MYSQL_UNIX_SOCKET)
    except Exception:
        return False


import os  # 放在这里避免上面引用报错


def _connect_db_once():
    params = dict(DBCFG)
    if _unix_sock_available():
        params['unix_socket'] = MYSQL_UNIX_SOCKET
        params.pop('host', None)
        params.pop('port', None)
        if DEBUG:
            log('DB-CONNECT', f'UNIX try {MYSQL_UNIX_SOCKET}')
    else:
        params['host'] = DBCFG['host']
        params['port'] = DBCFG['port']
        if DEBUG:
            log('DB-CONNECT', f'TCP try {params["host"]}:{params["port"]}')
    conn = pymysql.connect(**params)
    if DEBUG:
        log('DB-CONNECT', 'UNIX ok' if 'unix_socket' in params else 'TCP ok')
    return conn


# ---------------- 稳定连接池 ----------------

class MySQLPool:
    def __init__(self, maxsize=16):
        self._q = Queue(maxsize)
        self._max = maxsize
        self._created = 0
        self._lock = threading.Lock()
        if DEBUG:
            log('DB-POOL', f'init max={maxsize} prefill=0')

    def _create_if_allowed(self):
        with self._lock:
            if self._created >= self._max:
                return None
            self._created += 1
        try:
            return _connect_db_once()
        except Exception:
            with self._lock:
                self._created -= 1
            raise

    def acquire(self, timeout=MYSQL_POOL_TIMEOUT):
        if DEBUG:
            log('DB', 'pool.acquire()')
        try:
            conn = self._q.get_nowait()
            if DEBUG:
                log('DB-POOL', 'acquire fast-path')
        except Empty:
            conn = self._create_if_allowed()
            if conn is None:
                if DEBUG:
                    log('DB-POOL', 'acquire wait')
                conn = self._q.get(timeout=timeout)

        # 健康检查
        try:
            conn.ping(reconnect=True)
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            with self._lock:
                self._created -= 1
            conn = self._create_if_allowed()
            if conn is None:
                conn = self._q.get(timeout=timeout)
        return conn

    def release(self, conn):
        try:
            try:
                conn.ping(reconnect=True)
            except Exception:
                try:
                    conn.close()
                except Exception:
                    pass
                with self._lock:
                    self._created -= 1
                return
            self._q.put_nowait(conn)
            if DEBUG:
                log('DB-POOL', 'release -> queued')
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            with self._lock:
                self._created -= 1

    def closeall(self):
        while True:
            try:
                c = self._q.get_nowait()
            except Empty:
                break
            try:
                c.close()
            except Exception:
                pass
        with self._lock:
            self._created = 0


DBPOOL = None


class db_connection:
    def __init__(self, timeout=MYSQL_POOL_TIMEOUT):
        self.timeout = timeout
        self.conn = None

    def __enter__(self):
        global DBPOOL
        if DBPOOL is None:
            DBPOOL = MySQLPool(maxsize=MYSQL_POOL_MAX)
        self.conn = DBPOOL.acquire(timeout=self.timeout)
        return self.conn

    def __exit__(self, et, ev, tb):
        if self.conn:
            DBPOOL.release(self.conn)


def _close_pool_at_exit():
    global DBPOOL
    try:
        if DBPOOL:
            DBPOOL.closeall()
    except Exception:
        pass


atexit.register(_close_pool_at_exit)


# ---------------- 通用表结构工具 ----------------

def table_meta(conn, table):
    with conn.cursor() as c:
        c.execute(f"SHOW COLUMNS FROM `{table}`")
        return [
            {
                "Field": r['Field'],
                "Null": r['Null'],
                "Default": r['Default'],
                "Type": r['Type'],
                "Key": r.get('Key', ''),
                "Extra": r.get('Extra', ''),
            }
            for r in c.fetchall()
        ]


def default_for(coltype):
    t = (coltype or '').lower()
    if any(x in t for x in ['int', 'decimal', 'float', 'double', 'bit']):
        return 0
    if 'date' in t or 'time' in t:
        return int(time.time())
    return ''


def ensure_required_fields(row, meta):
    for col in meta:
        # 跳过 auto_increment 列
        if 'auto_increment' in (col.get('Extra') or '').lower():
            continue
        if col['Null'] == 'NO' and col['Default'] is None and col['Field'] not in row:
            row[col['Field']] = default_for(col['Type'])


def col_alias(cols, *candidates):
    for n in candidates:
        if n in cols:
            return n
    return candidates[0]


def get_table_columns(conn, table):
    with conn.cursor() as c:
        c.execute(f"SHOW COLUMNS FROM `{table}`")
        return set(r['Field'] for r in c.fetchall())


def ensure_idx_name_author(conn):
    try:
        with conn.cursor() as c:
            c.execute(
                "ALTER TABLE `jieqi_article_article` "
                "ADD INDEX `idx_name_author` (`articlename`,`author`)"
            )
        conn.commit()
        log('SCHEMA', 'ADD INDEX jieqi_article_article.idx_name_author (`articlename`,`author`)')
    except Exception as e:
        log('SCHEMA', f'create index name_author ignore: {e}')


def create_unique_index_article_order(conn):
    try:
        with conn.cursor() as c:
            c.execute(
                "ALTER TABLE `jieqi_article_chapter` "
                "ADD UNIQUE KEY `uniq_article_order` (`articleid`,`chapterorder`)"
            )
        conn.commit()
        log('SCHEMA', 'create index uniq_article_order ok')
    except Exception as e:
        log('SCHEMA', f'create index uniq_article_order ignore: {e}')


# ---------------- 具体业务操作：书 / 章 ----------------

def fetch_article_record(conn, name, author):
    """
    返回 {id, fullflag?}，fullflag 不存在则默认 0
    """
    with conn.cursor() as c:
        c.execute(
            "SELECT `articleid` AS id, "
            "       COALESCE(`fullflag`, 0) AS fullflag "
            "FROM `jieqi_article_article` "
            "WHERE `articlename`=%s AND `author`=%s "
            "LIMIT 1",
            (name, author),
        )
        row = c.fetchone()
        if not row:
            return None
        return {"id": int(row['id']), "fullflag": int(row.get('fullflag', 0))}


def upsert_article(conn, name, author, status_finished: bool):
    """
    写入 / 更新书元信息：
      - 若已存在：更新 lastupdate / fullflag（若列存在）
      - 若不存在：插入一行，设置 fullflag（若列存在）
    返回 articleid
    """
    cols = get_table_columns(conn, "jieqi_article_article")
    k_id = col_alias(cols, 'articleid', 'aid', 'id')
    k_name = col_alias(cols, 'articlename', 'name', 'title')
    k_auth = col_alias(cols, 'author', 'writer')

    now = int(time.time())
    fullflag_val = 1 if status_finished else 0
    has_fullflag = 'fullflag' in cols

    existing = fetch_article_record(conn, name, author)
    if existing:
        aid = existing['id']
        sets = ["`lastupdate`=%s"]
        params = [now]
        if has_fullflag:
            sets.append("`fullflag`=%s")
            params.append(fullflag_val)
        params.append(aid)
        with conn.cursor() as c:
            c.execute(
                f"UPDATE `jieqi_article_article` "
                f"SET {','.join(sets)} WHERE `{k_id}`=%s",
                params,
            )
            conn.commit()
        return aid

    meta = table_meta(conn, "jieqi_article_article")
    row = {k_name: name, k_auth: author, 'lastupdate': now, 'postdate': now}
    if has_fullflag:
        row['fullflag'] = fullflag_val
    ensure_required_fields(row, meta)
    cols2 = list(row.keys())
    sql = (
        f"INSERT INTO `jieqi_article_article` "
        f"({','.join(f'`{c}`' for c in cols2)}) "
        f"VALUES ({','.join(['%s'] * len(cols2))})"
    )
    with conn.cursor() as c:
        c.execute(sql, [row[k] for k in cols2])
        conn.commit()

    existing2 = fetch_article_record(conn, name, author)
    return existing2['id'] if existing2 else 0


def get_existing_chapter_orders(conn, aid):
    with conn.cursor() as c:
        c.execute(
            "SELECT `chapterorder` AS o "
            "FROM `jieqi_article_chapter` WHERE `articleid`=%s",
            (aid,),
        )
        return set(int(r['o']) for r in c.fetchall())


def _chapter_id_col(conn):
    cols = get_table_columns(conn, "jieqi_article_chapter")
    return col_alias(cols, 'chapterid', 'cid', 'id')


def fetch_chapter_id(conn, aid, order):
    kid = _chapter_id_col(conn)
    with conn.cursor() as c:
        c.execute(
            f"SELECT `{kid}` AS cid "
            f"FROM `jieqi_article_chapter` "
            f"WHERE `articleid`=%s AND `chapterorder`=%s "
            f"LIMIT 1",
            (aid, order),
        )
        row = c.fetchone()
        return int(row['cid']) if row else 0


def ensure_chapter_row(conn, aid, order, name, url):
    """
    确保 (articleid, chapterorder) 存在，返回 chapterid。
    不在这里写正文，只写元数据。
    """
    cols = get_table_columns(conn, "jieqi_article_chapter")
    k_aid = col_alias(cols, 'articleid', 'aid')
    k_ord = col_alias(cols, 'chapterorder', 'displayorder', 'chapter_index')
    k_name = col_alias(cols, 'chaptername', 'title', 'name')

    now = int(time.time())
    meta = table_meta(conn, "jieqi_article_chapter")
    row = {
        k_aid: int(aid),
        k_ord: int(order),
        k_name: name,
        'lastupdate': now,
        'size': 0,
        'isvip': 0,
        'display': 0,
    }
    if 'chapterurl' in cols:
        row['chapterurl'] = url

    ensure_required_fields(row, meta)

    kv = list(row.keys())
    sql = (
        f"INSERT INTO `jieqi_article_chapter` "
        f"({','.join(f'`{k}`' for k in kv)}) "
        f"VALUES ({','.join(['%s'] * len(kv))}) "
        f"ON DUPLICATE KEY UPDATE "
        f"`chaptername`=VALUES(`chaptername`),"
        f"`lastupdate`=VALUES(`lastupdate`)"
    )
    with conn.cursor() as c:
        c.execute(sql, [row[k] for k in kv])
        conn.commit()

    cid = fetch_chapter_id(conn, aid, order)
    return cid


def update_chapter_size(conn, cid, size_bytes):
    kid = _chapter_id_col(conn)
    now = int(time.time())
    with conn.cursor() as c:
        c.execute(
            f"UPDATE `jieqi_article_chapter` "
            f"SET `size`=%s, `lastupdate`=%s "
            f"WHERE `{kid}`=%s",
            (int(size_bytes), now, int(cid)),
        )
        conn.commit()
