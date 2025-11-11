#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
保持原有启动方式的入口脚本：
    python3 jieqi24_fullsite_crawler.py
"""

from jieqi_crawler.main import main

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
