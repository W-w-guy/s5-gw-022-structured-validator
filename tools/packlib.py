# -*- coding: utf-8 -*-
"""交付包的排除清单：**唯一来源**。

make_zip.py 与 make_sums.py 若各写一份，必然漂移——实测过两次：
一次 zip 34 条而 SUMS 只 30 条，一次 __init__.py 全被漏掉。
所以常量只写在这里，两边 import 同一个。

★ 不能用 `f.startswith("_")` 排除临时文件：那条会把 __init__.py 一起排掉，
  本地 pytest 因为 PEP 420 的 namespace package 照样能跑，本机全绿也发现不了。
  一律用显式前缀表。
"""
from __future__ import annotations

import os

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".hypothesis", ".git",
             "dist", ".mypy_cache", ".ruff_cache"}

# 显式前缀：临时/中间/私有文件
SKIP_PREFIX = ("_mut", "_probe", "_tmp", "_verify", "_pull", "_fresh",
               "_bak", "_verified", "_recv", "_srv", "_prop", "_msg",
               "_sol", "_vwin", "_gh", "_patch", "_wl")

# 扩展名：不进包
SKIP_EXT = {".pyc", ".pyo", ".db", ".sqlite", ".zip"}

# 注：.log 不排除 —— 双平台运行日志是交付证据，必须进包（ACCEPTANCE.md 引用了它）。
#     但 docs/ 不参与 SHA256SUMS（见 SUMS_SKIP_PREFIX），因为它们属于运行记录。

# 报告类（每次运行都变）不进 SHA256SUMS。xlsx 是 zip 容器，带本地时间戳
# 与 create_system，同机连跑两次字节都不同，不能进校验和。
SUMS_SKIP_EXT = {".xlsx"}
# docs/ 里的双平台日志是交付证据、且不会被重跑覆盖，所以**要进校验和**。
# 只有「每次运行都会重新生成的产物」（截图、性能 json）才排除——
# 那种文件进了 SUMS，买家跑一遍测试再校验必然 FAILED。
SUMS_SKIP_PREFIX = ()
SUMS_SELF = "SHA256SUMS"

# 明确要进包的顶层条目
INCLUDE = ["pkg", "tests", "tools", "data", "docs",
           "ACCEPTANCE.md", "DATA_PROVENANCE.md", "README.md", "CROSS_PLATFORM.md",
           "pytest.ini", "verify.py", "requirements.txt"]


def is_skipped_dir(name):
    return name in SKIP_DIRS or name.startswith(SKIP_PREFIX)


def is_skipped_file(name):
    if name in (".gitignore",):
        return False
    if name.startswith(SKIP_PREFIX):
        return True
    return os.path.splitext(name)[1].lower() in SKIP_EXT

