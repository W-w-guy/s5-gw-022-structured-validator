# 验收说明（ACCEPTANCE）— S5-GW-022 结构化输出校验器

四条验收标准逐条对应。每条的「实际输出原文」都是从本机与验证机上**真实运行**
抄回来的，不是概述。复核命令都在包内、都能直接跑通。

一键全量复跑：

```bash
python verify.py
```

Windows 侧实测：`SUMMARY 13/13 PASS | SKIP 0`（完整日志见 `docs/verify_win.log`，
Ubuntu 侧见 `docs/verify_ubuntu.log`）。

## 验收证据（四元组）

AC1 原文：带代码围栏和前后说明文字的合法 JSON 被判定为 valid（单元测试）
判定方式：三条独立用例分别覆盖「只有围栏」「只有说明文字」「两者都有」，另有围栏无语言标签、字符串内含花括号、转义引号、前后各一个对象只取第一个。边界在于：围栏剥离与说明文字剥离是两段独立逻辑，合并成一个用例时其中一段坏掉另一段仍能兜住，测试不会红，所以必须拆开。
复核命令：python -m pytest -v tests/test_ac1_extract.py
实际输出原文：[PASS] AC1 单元测试 9 passed (tests/test_ac1_extract.py) —— 含 test_fenced_valid_fixture_from_disk PASSED，来自磁盘夹具 V04。

AC2 原文：缺少必填字段时 errors 中的 JSON Pointer 指向缺失字段的父路径（单元测试）
判定方式：四个位置各一条——顶层缺失父路径为根（RFC 6901 空串 ""，不是 "/"）、嵌套一层为 /order、嵌套两层数组元素为 /order/lines/0、第二个元素为 /order/lines/1；字段名含 / 与 ~ 时按 RFC 6901 转义成 ~1 与 ~0。另配反证：pointer 不得以 /sku 结尾（否则指向字段本身而非父路径）。
复核命令：python -m pytest -v tests/test_ac2_pointer.py
实际输出原文：[PASS] AC2 单元测试 9 passed (tests/test_ac2_pointer.py) —— test_top_level_missing_points_to_empty_root PASSED、test_pointer_is_not_the_field_itself PASSED。

AC3 原文：截断的 JSON 判定为 invalid_json（单元测试）
判定方式：四种截断形态各一条（缺右花括号、字符串未闭合、停在逗号、停在冒号、数组未闭合），均断言 status=invalid_json 且 truncated=True；另配反证——尾逗号与单引号是「结构完整但非法」，必须 status=invalid_json 且 truncated=False。这条专抓「把所有解析失败一律标成 truncated」的偷懒写法，那样 truncated 字段就失去信息量。
复核命令：python -m pytest -v tests/test_ac3_truncated.py
实际输出原文：[PASS] AC3 单元测试 10 passed (tests/test_ac3_truncated.py) —— test_trailing_comma_is_invalid_but_not_truncated PASSED。

AC4 原文：fixture 不少于 20 条且全部单元测试通过（测试输出）
判定方式：条数硬断言 >= 20（实测 31 条）；id 唯一性断言；工单点名的 5 类形态（合法 / 非法 JSON / 字段缺失 / 类型错误 / 多余字段）逐类断言必须存在；31 条逐条比对「状态 + pointer 序列 + 错误类型序列 + 错误条数」；官方 jsonschema 与内置 lite 引擎在 31 条上结论必须完全一致；errors 上限 20 条但 errors_total 报真实总数（用 25 个必填字段构造，实得 20/25）。边界在于默认字符串上限取 8000 通过、8001 不合格（两条只差 1 个字符）。
复核命令：python -m pytest -v tests/test_ac4_fixtures.py
实际输出原文：[PASS] AC4 单元测试 7 passed (tests/test_ac4_fixtures.py) —— test_fixture_count_at_least_20 PASSED、test_all_five_shapes_present PASSED、test_lite_engine_agrees_with_official_on_every_fixture PASSED、test_error_cap_is_20 PASSED（len(errors)==20 且 errors_total==25）。

## 全量与自检

全量单元测试：python -m pytest -v tests
实际输出原文：47 passed —— 分项之和 9+9+10+7+12 = 47 与全量相等（防漏跑测试文件），该项由 verify.py 断言 [PASS] 分项之和 == 全量 47 == 47。

变异测试：python tools/mutate.py
实际输出原文：MUTATION PASS CAUGHT 13/13 | MISSED 0 | INVALID 0 | WEAK 0 —— 13 处变异分别改坏围栏剥离、说明文字剥离、父路径语义、截断判定、默认上限 8000→8001、错误上限 20→5、RFC 6901 转义顺序、错误类型映射、官方分支 pointer、多余字段提取、网关透传、网关阻断、lite 引擎 required 路径，每一处都使 2~18 条用例变红。全部变异只在临时副本做，交付树 27 个文件 sha256 全程未变。

打包闸门自测：python tools/selftest_gate.py
实际输出原文：GATE SELFTEST PASS PASS 7 / FAIL 0 —— 干净树放行；注入 M1~M5 残留各被拒绝且点名 rc=2；把闸门改成无条件放行后注入的残留确实过去了（证明前 5 条 PASS 靠闸门生效，不是巧合）。

PII 自查：python tools/selftest_pii.py 与 python tools/pii_scan.py
实际输出原文：SELFTEST 6/6 命中 | 误报 0；SCANNED files=19 hits=0。

## 边界与约束

- errors 最多 20 条（工单原文），超出部分不返回但 errors_total 给出真实总数——这是为了避免「截断后看起来全对了」。
- 默认字符串上限只对字符串**值**生效，不检查字段名长度。
- 未声明 maxLength 时按 8000 判；已声明时按声明的判，不再套 8000（测试 test_declared_maxlength_takes_precedence 守着）。
- 网关策略：校验不通过返回 422 而非 200，便于上游在 HTTP 层直接判断；未配置 schema_id 的路由原样透传且不加 x_gw.* 头。
- lite_schema.py 不支持 format / if-then-else / patternProperties / uniqueItems。用到这些的 schema 请装 jsonschema；不装时这些关键字被记录进 IGNORED_KEYWORDS，不静默忽略。
