# -*- coding: utf-8 -*-
"""一键复跑：四条 AC 分项 -> 全量 -> 变异 -> 打包闸门 -> PII 自查。

用法：
    python verify.py            # 全量（含变异与闸门自测）
    python verify.py --fast     # 跳过变异与闸门自测
    python verify.py --strict   # 缺任何依赖即判 FAIL（交付方自验用）

退出码 0 表示全过。

★ 这里数测试总数不用 `-q` + 正则取 `N passed`：包内 pytest.ini 若含
  addopts，再传 -q 就是双重静默，输出全是进度点，汇总行可以缺失。
  统一用 `-v` 并显式清空 addopts，然后数 `PASSED` 行。
★ 分项之和必须等于全量：漏跑一个测试文件会立刻暴露。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PASS = FAIL = SKIP = 0
FAILED = []
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

BASE = [sys.executable, "-m", "pytest", "-v", "--no-header",
        "-p", "no:cacheprovider", "-o", "addopts="]

AC_FILES = [
    ("AC1", "tests/test_ac1_extract.py",
     "带代码围栏和前后说明文字的合法 JSON 被判定为 valid"),
    ("AC2", "tests/test_ac2_pointer.py",
     "缺少必填字段时 errors 中的 JSON Pointer 指向缺失字段的父路径"),
    ("AC3", "tests/test_ac3_truncated.py",
     "截断的 JSON 判定为 invalid_json"),
    ("AC4", "tests/test_ac4_fixtures.py",
     "fixture 不少于 20 条且全部单元测试通过"),
]

STRICT = "--strict" in sys.argv
FAST = "--fast" in sys.argv


def rec(ok, name, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("[PASS] %s%s" % (name, ("  " + detail) if detail else ""))
    else:
        FAIL += 1
        FAILED.append(name)
        print("[FAIL] %s%s" % (name, ("  " + detail) if detail else ""))


def skip(name, why):
    global SKIP
    if STRICT:
        return rec(False, name, "SKIP 但 --strict 要求必须真跑：" + why)
    SKIP += 1
    print("[SKIP] %s  %s" % (name, why))


def run(args, timeout=600):
    return subprocess.run(args, cwd=HERE, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=NO_WINDOW)


def n_passed(out):
    return len(re.findall(r"\bPASSED\b", out))


def main():
    total_ac = 0
    print("=" * 74)
    print("分项：逐条 AC 跑对应测试文件")
    print("=" * 74)
    for ac, path, title in AC_FILES:
        r = run(BASE + [path])
        n = n_passed(r.stdout)
        total_ac += n
        ok = r.returncode == 0 and n > 0
        rec(ok, "%s 单元测试  %d passed (%s)" % (ac, n, path),
            "" if ok else "rc=%d 输出尾部：%s" % (r.returncode, r.stdout[-400:]))
        print("      AC 原文：%s" % title)

    print("=" * 74)
    print("全量：pytest tests/")
    print("=" * 74)
    r = run(BASE + ["tests"])
    n_all = n_passed(r.stdout)
    rec(r.returncode == 0 and n_all > 0,
        "全量单元测试  %d passed" % n_all,
        "" if r.returncode == 0 else r.stdout[-800:])


    print("=" * 74)
    print("契约：三态、纯函数、默认上限、网关接入、双轨交叉验证")
    print("=" * 74)
    r = run(BASE + ["tests/test_contract.py"])
    n_contract = n_passed(r.stdout)
    total_ac += n_contract          # 契约测试也是分项之一，必须计入总和
    rec(r.returncode == 0 and n_contract > 0,
        "契约  %d passed (tests/test_contract.py)" % n_contract,
        "" if r.returncode == 0 else r.stdout[-600:])

    print("=" * 74)
    print("数据：夹具生成器幂等")
    print("=" * 74)
    r = run([sys.executable, os.path.join(HERE, "tools", "gen_fixtures.py"), "--check"])
    rec(r.returncode == 0, "fixtures.json 与生成器字面量一致",
        (r.stdout or "").strip()[:160])

    print("=" * 74)
    print("PII：检测器自测 + 全树扫描")
    print("=" * 74)
    r = run([sys.executable, os.path.join(HERE, "tools", "selftest_pii.py")])
    rec(r.returncode == 0, "PII 检测器自测",
        (r.stdout or "").strip().splitlines()[-1] if r.stdout else "")
    r = run([sys.executable, os.path.join(HERE, "tools", "pii_scan.py")])
    rec(r.returncode == 0 and "hits=0" in (r.stdout or ""), "全树 PII 扫描 hits=0",
        (r.stdout or "").strip().splitlines()[-1] if r.stdout else "")

    if FAST:
        skip("变异测试", "--fast")
        skip("打包闸门自测", "--fast")
    else:
        print("=" * 74)
        print("变异：改坏每处规则，断言必须变红")
        print("=" * 74)
        r = run([sys.executable, os.path.join(HERE, "tools", "mutate.py")], timeout=900)
        out = r.stdout or ""
        print(out[-3000:])
        rec(r.returncode == 0 and "MISSED 0" in out and "INVALID 0" in out,
            "变异测试  " + (re.search(r"MUTATION (PASS|FAIL).*", out).group(0)
                            if re.search(r"MUTATION (PASS|FAIL).*", out) else "无汇总行"))

        print("=" * 74)
        print("闸门：变异残留物不得被打进包")
        print("=" * 74)
        r = run([sys.executable, os.path.join(HERE, "tools", "make_zip.py"), "--check"])
        rec(r.returncode == 0, "打包闸门：源树无变异残留", (r.stdout or "").strip()[-200:])
        r = run([sys.executable, os.path.join(HERE, "tools", "selftest_gate.py")], timeout=600)
        rec(r.returncode == 0, "打包闸门自测（注入残留必须被拒 + 闸门失效时确实放行）",
            (r.stdout or "").strip().splitlines()[-1] if r.stdout else "")

    print("=" * 74)
    print("自洽：分项之和 == 全量（防漏跑测试文件）")
    print("=" * 74)
    rec(total_ac == n_all, "分项之和 == 全量  %d == %d" % (total_ac, n_all),
        "" if total_ac == n_all else "有测试文件没被分项覆盖，或重复计数")

    if PASS + SKIP != 0:
        print("=" * 74)
        print("SUMMARY %d/%d PASS | SKIP %d（未真跑，不计入通过）"
              % (PASS, PASS + FAIL, SKIP))
    if FAILED:
        print("FAILED: " + "; ".join(FAILED))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
