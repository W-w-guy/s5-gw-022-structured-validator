# -*- coding: utf-8 -*-
"""PII 检测器自测：每条模式各一条违规样例必须命中，正常文本必须 0 命中。

为什么需要它：如果正则写错，pii_scan 恒不命中，`hits=0` 就变成假绿。
「0 命中」只有在检测器被证明有效的前提下才有意义。

★ 样例用字符串拼接构造，避免本文件自身被 pii_scan 扫成命中。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))

import pii_scan as P

# (名称, 文本, 期望命中的类别)
CASES = [
    ("手机号", "联系" + "139" + "1234" + "5678", "mobile"),
    ("邮箱非保留域", "admin" + "@" + "corp-mail.cn", "email_domain"),
    ("身份证号", "310104" + "19900" + "101" + "1232", "idcard"),
    ("客户名称A", P.FORBIDDEN[0], "customer_name"),
    ("客户名称B", P.FORBIDDEN[1], "customer_name"),
    ("客户名称C", P.FORBIDDEN[2], "customer_name"),
]

CLEAN = [
    "示例邮箱 contact@example.com 属保留域",
    "掩码电话 138****0001 是演示写法",
    "样例商品 SAMPLE-001 价格 1990 分",
]


def main():
    ok = bad = 0
    for name, text, want in CASES:
        hits = P.scan_text("selftest", text)
        kinds = {h[1] for h in hits}
        if want in kinds:
            ok += 1
            print("[PASS] %s -> 命中 %s" % (name, want))
        else:
            bad += 1
            print("[FAIL] %s -> 期望 %s，实得 %s" % (name, want, kinds))
    fp = 0
    for text in CLEAN:
        hits = P.scan_text("selftest", text)
        if hits:
            fp += 1
            print("[FAIL] 正常文本被误报：%s -> %s" % (text, hits))
    print("SELFTEST %d/%d 命中 | 误报 %d" % (ok, len(CASES), fp))
    return 0 if (bad == 0 and fp == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
