# -*- coding: utf-8 -*-
import os
import pymysql

# 站点 / 策略相关
BASE_URL = os.environ.get("BASE_URL", "https://www.biquge123.com").rstrip("/")
SITE_KIND = os.environ.get("SITE_KIND", "auto").strip().lower()  # auto | biquge | 69shux

# 类别 / 翻页
# 对 biquge 系：当 SITE_KIND=biquge 时使用
BIQUGE_CATEGORIES = os.environ.get(
    "CATEGORIES",
    "xuanhuan,xianxia,dushi,junshi,wangyou,kehuan,kongbu,qita"
).split(",")

MAX_PAGES = int(os.environ.get("MAX_PAGES", "50"))
STOP_EMPTY_PAGES = 3

# 对 69shux 系：当 SITE_KIND=69shux 时使用
# 例如：CLASS_IDS="1,2,3,4,5,6,7,8"
CLASS_IDS = [
    s.strip() for s in os.environ.get("CLASS_IDS", "").split(",") if s.strip()
]

# 并发
BOOK_WORKERS = int(os.environ.get("BOOK_WORKERS", "2"))
CHAP_WORKERS = int(os.environ.get("CHAP_WORKERS", "16"))
DEBUG = int(os.environ.get("DEBUG", "0")) == 1

# 正文 TXT 存储
TXT_ROOT = os.environ.get("TXT_ROOT", "/www/wwwroot/jieqi24/files/article/txt")

# HTTP 编码
FORCE_ENCODING = os.environ.get("FORCE_ENCODING", "").strip().lower()

# 只采完本
ONLY_FINISHED = int(os.environ.get("ONLY_FINISHED", "0")) == 1

# MySQL 连接池配置
MYSQL_POOL_MAX = int(os.environ.get("MYSQL_POOL_MAX", "16"))
MYSQL_POOL_TIMEOUT = int(os.environ.get("MYSQL_POOL_TIMEOUT", "10"))
MYSQL_FORCE_TCP = int(os.environ.get("MYSQL_FORCE_TCP", "0")) == 1
MYSQL_UNIX_SOCKET = os.environ.get("MYSQL_UNIX_SOCKET", "/tmp/mysql.sock")

DBCFG = dict(
    host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
    port=int(os.environ.get("MYSQL_PORT", "3306")),
    user=os.environ.get("MYSQL_USER", "jieqi24"),
    password=os.environ.get("MYSQL_PASS", "Ei2KMk7hzHF8YfkM"),
    database=os.environ.get("MYSQL_DB", "jieqi24"),
    charset="utf8mb4",
    autocommit=True,
    cursorclass=pymysql.cursors.DictCursor,
)
