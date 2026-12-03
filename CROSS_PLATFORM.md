# 跨平台验证记录（CROSS PLATFORM）

## 一、两侧环境

| | 本机 | 验证机 |
|---|---|---|
| 系统 | Windows 11 | Ubuntu 24.04 (VM) |
| Python | 3.11.7 | **3.12.3** |
| pytest | 9.1.1 | **7.4.4** |
| jsonschema | **4.26.0** | **4.10.3** |
| Shell | PowerShell / cmd | bash |

Python 大版本、pytest 大版本、jsonschema 相差 16 个小版本——都是刻意选择
不同的环境，用来暴露「只在本机能跑」的问题。

## 二、两侧结论

| 项 | Windows | Ubuntu |
|---|---|---|
| `verify.py` SUMMARY | **13/13 PASS (SKIP 0)** | **13/13 PASS (SKIP 0)** |
| 分项测试 | AC1 9 / AC2 9 / AC3 10 / AC4 7 / 契约 12 | 同左 |
| 全量单元测试 | 47 passed | 47 passed |
| 分项之和 == 全量 | 47 == 47 | 47 == 47 |
| 变异测试 | CAUGHT 13/13 · MISSED 0 · INVALID 0 · WEAK 0 | 同左 |
| 打包闸门自测 | GATE SELFTEST PASS 7 / FAIL 0 | 同左 |
| PII 检测器自测 | SELFTEST 6/6 命中 · 误报 0 | 同左 |
| PII 全树扫描 | hits=0 | hits=0 |
| `sha256sum -c SHA256SUMS` | 26 条全 OK | 26 条全 OK，0 条 FAILED |

完整日志：`docs/verify_win.log`、`docs/verify_ubuntu.log`。

## 三、包内文件逐字节一致（25 个文件）

在 Ubuntu 上对解压后的每个文件算 sha256，与本机同名文件逐个比对：

```
比对文件数 25   差异 0
```

覆盖全部源码与文档：`pkg/` 5 个、`tests/` 6 个、`tools/` 7 个、
`data/fixtures.json`、`verify.py`、`pytest.ini`、`requirements.txt`、
`README.md`、`ACCEPTANCE.md`、`DATA_PROVENANCE.md`。

**注意这是怎么做到的**：所有文本文件写盘时显式 `newline="\n"`。
Python 在 Windows 用文本模式写文件默认是 CRLF，同一份 `.md` 两侧 sha256
必然不同——比 md5 会 100% 假阴性。所以「跨平台一致」不是运气，
是写文件时就规定好了换行。

## 四、为什么 zip 的 sha256 两侧会不同（这不是缺陷）

同一份源码在 Windows 与 Ubuntu 上分别打包，**zip 文件本身的 sha256 必然不同**：
zlib 是各平台自己的实现，deflate 输出字节不一样。

所以跨平台比较的对象是**包内文件内容**（上面第三节的 25 个文件逐字节相同），
不是 zip 字节。买家拿到 zip 后用 `sha256sum -c SHA256SUMS` 校验的也是
包内文件，与 zip 字节无关。

同平台连打两次 zip，sha256 相同（`make_zip.py` 固定了 `date_time` 与
`external_attr`），这一点由 `tools/make_zip.py` 保证；跨平台不保证，也不该保证。

## 五、双轨引擎在两侧都一致

主路径用官方 `jsonschema`，退路用内置 `pkg/lite_schema.py`。
两侧 jsonschema 版本相差 16 个，而 31 条 fixture 上
`(status, pointers, types)` 三元组**逐条相同**——这条由
`test_lite_engine_agrees_with_official_on_every_fixture` 在两个环境各跑一次。

这一项的价值：它证明交付件不依赖特定版本的第三方库。买家装 4.10 还是
4.26，或者干脆不装，结论都一样。

## 六、Ubuntu 侧怎么复现

```bash
# 1. 全新目录（不要在旧目录上重复解压：残留的 SHA256SUMS 会造成假 FAILED）
mkdir -p /tmp/fresh && cd /tmp/fresh && unzip -q /path/to/s5_gw_022_structured_validator.zip

# 2. 先验校验和
sha256sum -c SHA256SUMS

# 3. 跑全量
python3 -u verify.py
```

`verify.py` 里所有子进程调用都带 `encoding="utf-8", errors="replace"`。
Windows 默认按 GBK 解码子进程输出，中文会乱码（实测曾出现「鏂囦欢鍐� 3 鏉�」），
所以不能依赖默认编码。

另外所有 `subprocess` 都带 `creationflags=CREATE_NO_WINDOW`（仅 Windows），
否则 pytest 密集运行时（变异测试要跑 13 轮）会满屏弹命令行黑窗。
