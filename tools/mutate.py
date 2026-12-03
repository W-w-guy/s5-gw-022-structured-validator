# -*- coding: utf-8 -*-
"""变异测试：把每处关键规则改坏，验证断言真的会红。

四条判据：
  · INVALID   锚点没命中，或改完后语法不合法 —— 说明这条防线从没被验证过
  · CAUGHT    改坏后有**用例级** FAILED 行（不是只看 rc!=0）
  · WEAK      rc!=0 但一条 FAILED 都没有（收集/导入错误，说不清哪条规则失效）
  · MISSED    改坏后测试仍然全绿 —— 断言没咬住

★ 所有变异只在【临时副本】里做，交付树全程只读。
  判据不是「记得还原」，而是「从来没改过」：跑完比对交付树
  pkg/*.py 的 sha256 与开跑前是否一致，不一致直接判失败。

★ 为什么不能只看 rc!=0：把 engine.py 改成语法错误，pytest 也是 rc!=0
  （收集错误），但那和「断言抓住了缺陷」完全是两件事。之前踩过这个坑，
  把 rc=4 记成 CAUGHT，等于给自己发了一张假绿证书。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

COPY_DIRS = ("pkg", "tests", "data", "tools")
COPY_FILES = ("pytest.ini",)

# (编号, 相对路径, 原文（完整连续行块）, 改坏后)
MUTATIONS = [
    ("M1", "pkg/engine.py",
     "STRIP_CODE_FENCE = True",
     "STRIP_CODE_FENCE = False"),
    ("M2", "pkg/engine.py",
     "STRIP_PROSE_AROUND = True",
     "STRIP_PROSE_AROUND = False"),
    ("M3", "pkg/engine.py",
     "POINTER_TO_PARENT_ON_REQUIRED = True",
     "POINTER_TO_PARENT_ON_REQUIRED = False"),
    ("M4", "pkg/engine.py",
     "    if in_str or depth > 0:",
     "    if False:"),
    ("M5", "pkg/engine.py",
     "DEFAULT_STRING_MAX = 8000",
     "DEFAULT_STRING_MAX = 8001"),
    ("M6", "pkg/engine.py",
     "MAX_ERRORS = 20",
     "MAX_ERRORS = 5"),
    ("M7", "pkg/engine.py",
     'POINTER_ESCAPE = (("~", "~0"), ("/", "~1"))',
     'POINTER_ESCAPE = (("/", "~1"), ("~", "~0"))'),
    ("M8", "pkg/engine.py",
     '    "additionalProperties": "unexpected_field",',
     '    "additionalProperties": "unexpected_field_x",'),
    ("M9", "pkg/validator.py",
     "                ptr = E.to_pointer(parts)",
     "                ptr = E.parent_pointer(parts)"),
    ("M10", "pkg/validator.py",
     '            if m:\n                parts = parts + [m.group(1)]',
     '            if False:\n                parts = parts if m else parts'),
    ("M11", "pkg/gateway.py",
     '        if sid is None:\n            return 200, {}, {"raw": raw_text, "schema_id": None}',
     '        if sid is None:\n            return 200, {HEADER_SCHEMA_VALID: "valid"}, {"raw": raw_text, "schema_id": None}'),
    ("M12", "pkg/gateway.py",
     "            return 422, headers, body",
     "            return 200, headers, body"),
    ("M13", "pkg/lite_schema.py",
     '                errs.append(_err(path, "required", "缺少 %s" % name, missing=name))',
     '                errs.append(_err(path + [name], "required", "缺少 %s" % name, missing=name))'),
]


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


SRC_DIRS = ("pkg", "tests", "tools", "data")
SRC_ROOT_EXT = (".py", ".ini")


def _tree_sha(root):
    """只对**源码树**取快照：pkg/ tests/ tools/ data/ 与根目录的 .py/.ini。

    ★ 不扫整个目录树：买家很可能把 verify 输出 tee 到根目录的某个 .log，
      那个文件在变异期间被持续追加，sha 必然变——于是判成「交付树被改动」，
      是假红。判据要精确表达「变异只在临时副本里做，源码树只读」，
      而不是「期间任何人都不许碰这个目录里的任何文件」。
    """
    out = {}
    roots = []
    for d in SRC_DIRS:
        p = os.path.join(root, d)
        if os.path.isdir(p):
            roots.append(p)
    roots.append(root)
    for r in roots:
        for dirpath, dirnames, files in os.walk(r):
            dirnames[:] = [d for d in dirnames
                           if d not in ("__pycache__", "dist", ".pytest_cache")]
            for f in files:
                if f.endswith(".pyc"):
                    continue
                p = os.path.join(dirpath, f)
                rel = os.path.relpath(p, root)
                if os.sep in rel:
                    top = rel.split(os.sep)[0]
                    if top not in SRC_DIRS:
                        continue
                elif not f.endswith(SRC_ROOT_EXT):
                    continue
                out[rel] = _sha(p)
    return out


def _copy_tree(dst):
    for d in COPY_DIRS:
        src = os.path.join(HERE, d)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, d),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for f in COPY_FILES:
        shutil.copy2(os.path.join(HERE, f), os.path.join(dst, f))


def _purge(path):
    """逐项删除临时副本（执行环境不给用递归删除库）。"""
    if not os.path.isdir(path):
        return
    for dirpath, dirnames, filenames in os.walk(path, topdown=False):
        for f in filenames:
            try:
                os.chmod(os.path.join(dirpath, f), 0o666)
                os.remove(os.path.join(dirpath, f))
            except OSError:
                pass
        for d in dirnames:
            try:
                os.rmdir(os.path.join(dirpath, d))
            except OSError:
                pass
    try:
        os.rmdir(path)
    except OSError:
        pass


def _run_pytest(root):
    return subprocess.run([sys.executable, "-m", "pytest", "-v", "--no-header",
                           "-p", "no:cacheprovider", "-o", "addopts=", "tests"],
                          cwd=root, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=300, creationflags=NO_WINDOW)


def _compile_ok(path):
    return subprocess.run([sys.executable, "-m", "py_compile", path],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", creationflags=NO_WINDOW).returncode == 0


def _write(p, s):
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def main():
    print("=" * 74)
    print("关于本输出的读法：下面每一行 [CAUGHT] 都是【故意把规则改坏后，")
    print("测试正确地变红了】——这是它应该有的样子，不是交付件坏了。")
    print("要看的只有 MISSED（断言没咬住）与 INVALID（锚点失效）。")
    print("=" * 74)

    before = _tree_sha(HERE)
    tmp = tempfile.mkdtemp(prefix="gw2147_mut_")
    caught = missed = invalid = weak = 0
    try:
        _copy_tree(tmp)
        base = _run_pytest(tmp)
        if base.returncode != 0:
            print("[FAIL] 原件在临时副本里就不绿，变异结论无意义")
            print(base.stdout[-1500:])
            return 3
        n0 = len([l for l in base.stdout.splitlines() if "PASSED" in l])
        print("[PASS] 原件基线：%d passed" % n0)

        for mid, rel, old, new in MUTATIONS:
            target = os.path.join(tmp, rel.replace("/", os.sep))
            src = open(target, encoding="utf-8").read()
            if old not in src:
                invalid += 1
                print("[INVALID] %s 锚点没命中（%s）：%s" % (mid, rel, old[:60]))
                continue
            _write(target, src.replace(old, new, 1))
            if not _compile_ok(target):
                invalid += 1
                print("[INVALID] %s 改坏后语法不合法（%s）" % (mid, rel))
                _write(target, src)
                continue
            r = _run_pytest(tmp)
            out = r.stdout or ""
            nfail = len([l for l in out.splitlines() if l.strip().startswith("FAILED")
                         or " FAILED " in l])
            if r.returncode == 0:
                missed += 1
                print("[MISSED]  %s 改坏后测试仍全绿（%s）" % (mid, rel))
            elif nfail == 0:
                weak += 1
                print("[WEAK]    %s rc=%d 但无用例级 FAILED（%s）" % (mid, r.returncode, rel))
            else:
                caught += 1
                print("[CAUGHT]  %s -> 测试正确地变红了，%d 条用例失败（%s）" % (mid, nfail, rel))
            _write(target, src)

        after = _run_pytest(tmp)
        if after.returncode != 0:
            print("[FAIL] 还原后仍不绿，说明还原不干净")
            print(after.stdout[-1200:])
            return 4
        print("[PASS] 还原后重新全绿")
    finally:
        _purge(tmp)

    now = _tree_sha(HERE)
    if now != before:
        changed = [k for k in set(list(before) + list(now)) if before.get(k) != now.get(k)]
        print("[FAIL] 交付树被改动：%s" % changed)
        return 5
    print("[PASS] 交付树全程只读（%d 个文件 sha256 未变）" % len(before))

    total = len(MUTATIONS)
    ok = (missed == 0 and invalid == 0 and weak == 0 and caught == total)
    print("MUTATION %s  CAUGHT %d/%d | MISSED %d | INVALID %d | WEAK %d"
          % ("PASS" if ok else "FAIL", caught, total, missed, invalid, weak))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
