# v4.273 — 修 v4.272 引入的 CI 回归：`badlabel` 负例不可移植

- 日期：2026-12-12
- 任务：**回归修复**（v4.272 的补丁）。
- 影响面：`tests/tcp_connect_e2e_test.py`、`docs/07-gaps.md`（新增 §7.61 ⑮）。

## 症状

v4.272 给 `t198` 加了"不存在的域名必须 fail-fast"的真负例，其中 `badlabel`
（80 字节单标签）在 **Windows 上不成立**：

| 平台 | 80 字节单标签 |
|---|---|
| Linux | `getaddrinfo` 直接判格式错（`EAI_NONAME`）→ fail-fast ✅ |
| **Windows** | **`GetAddrInfoA` 接受它** → 走成功路径、rc=0 ❌ |

Windows CI 因此红了一次（`[FAIL] stage-0 侧 负例 badlabel：rc=1 + stderr 诊断`）。

**这不是编译器分叉，是平台差异** —— 每侧的两个编译器各自一致。

## 修法

`NEG_MODES` 从 `(mode, why)` 扩展成 `(mode, why, only_on)`：

```python
NEG_MODES = [
    ("badhost",  "invalid.invalid：RFC 2606 保留 TLD，保证 NXDOMAIN", None),
    ("badlabel", "80 字节单标签：超过 DNS 标签上限 63…", "posix"),
]
```

`badlabel` 标 `"posix"`，Windows 上记 SKIP 并指向 `07-gaps.md` §7.61 ⑮。
`badhost`（`invalid.invalid`）**全平台保证 NXDOMAIN**，保持不变。

## 教训

**负例的"保证失败"必须按平台分别论证。**

"这个输入一定让解析失败"在 Linux 上靠 `EAI_NONAME`、在 Windows 上靠什么？
**没有论证过的"保证"，就是下一条会红的断言。**

RFC 2606 的 `.invalid` 之所以可移植，是因为它的"保证"来自**标准**
（保留 TLD 永不解析），而不是来自某个实现解析器的宽松/严格程度。
**选负例输入时，要选"标准保证失败"的，而不是"某个实现恰好拒绝"的。**

## 附带记录（环境事实）

修这版时发现主树 `build/qlmc.exe` 是 **v4.260 的旧二进制**（`4df2b2db…`），
本地跑 `tests/tcp_connect_e2e_test.py` 的 **qlmc 侧**负例会因编译器过期而
误报 `rc=11`（旧的自定义退出码）。

**规则：全局门禁一律带 `--qlmc <刚构建的副本>`，或者先重建 `build/qlmc.exe`，
不要直接用它。** 这条已补进 `06-status.md`。
