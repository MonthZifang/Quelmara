# v4.279 — 字符串转义表少 7 项：`\r` 被解码成字母 `r`

- 日期：2026-12-12
- 版本：v4.279（base `71f3518` = v4.277）
- 任务：**统一核心** —— 收字符串字面量的转义分叉（`tests/t44_str` / `tests/t46_json`）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（新增 `_esc_byte`；重写 `_unescape_str`；
  **删掉 `lex` 里普通字符串的内联副本**）、新夹具 `tests/selfhost/s90_str_escapes.qma`、
  `tests/qlmc_test.py`（`CASES` 末尾追加）。

## 现象

```
tests/t44_str.qma   : qlmc rc=1 [assert failed: trim]      stage-0 rc=0 [ok t44_str]
tests/t46_json.qma  : qlmc rc=1 [assert failed: ws ok]     stage-0 rc=0 [ok t46_json]
```

两条看起来是"空白字符判定"问题，其实不是：两处的判空白代码
（`c == 32 || 9 || 10 || 13`）**本来就对**。病根在**词法期的字符串字面量**。

## 根因：`\r` 被解码成字母 `r`（114）

对 `"A<esc>B"` 逐字节实测（qlmc vs stage-0）：

| 转义 | qlmc（修前） | 正确 |
|---|---|---|
| `\r` | **114 ('r')** | 13 |
| `\v` | **118 ('v')** | 11 |
| `\f` | **102 ('f')** | 12 |
| `\0` | **48 ('0')** | 0 |
| `\n` `\t` `\"` `\\` `\xNN` | 正确 | 正确 |

于是 `str_trim("  \t hi \r\n ")` 在 qlmc 眼里是 `"  \t hi r\n "` → 右裁剪停在 `r`；
`json_parse(" \r\n\t { } ")` 同理在 `r` 处解析失败。

stage-0 的权威表是 `tools/stage0/qlm_index.py:172` 的 `_STR_ESC`，**11 项**：
`\n \t \r \0 \a \b \f \v \" \\ \'`（外加 `\xNN`）。qlmc 只实现了 4 项，
其余落进"原样取字面"兜底 —— 与 stage-0 的 `_STR_ESC.get(esc, esc)` 同一条兜底，
但**表里少了 7 项**。

## 更隐蔽的地方：qlmc 里这张表有**两份**

`_unescape_str` 是 v1.61 为**插值字符串**抽出来的；而**普通字符串**的词法路径
（`lex` 里遇到 `"` 的那段）一直带着**自己的内联副本**，也是只认那 4 项。

**这是本版最重要的发现**：我第一次只改了 `_unescape_str`，冷编后 t44/t46
**仍然红**（实测 `\r` 还是 114）—— 因为普通字符串根本不走那个函数。

修法：普通字符串那段改成"只扫到结束引号、把转义原样收进 buf，解码统一交给
`_unescape_str`" —— **删掉重复表，单一出处**；`_unescape_str` 里新增
`_esc_byte` 做字母 → 字节映射，**照 stage-0 的表逐项对齐**（含 `\a \b \'`）。
未知转义仍"取字面"（与 stage-0 一致，**不报错**）；`\xNN` 分支原样保留。

## 一般化（结构与"两侧表不一致"同源，但更隐蔽）

> **"同一侧存在两张功能相同的表"比"两侧表不一致"更隐蔽** —— 因为改第一份时
> 你会以为改完了，而它连"两个后端"这个提醒都不给你。
>
> 同类形状：本条的转义表（`_unescape_str` 用于插值 / `lex` 内联用于普通字符串）、
> `_op_names_str`（名字表 vs `OP_*` 常量，见 v4.281）、IAT 名字表
> （v4.250 / §7.53 的 33 vs 34）。
>
> **通用检查：改任何"映射表"之前，先 grep 表内容的特征字符串，看它出现在几处。**

## 结构性缺口（比这三个 bug 更重要）

`diff_sweep.py` 默认只扫 `tests/selfhost/`，而 **`tests/` 根目录下的 228 个
`.qma` 从来没有任何 qlmc 差分门禁** —— 这正是 t44/t46/t129 能藏这么久的原因
（它们都在 `tests/` 根目录）。本版修完三条之后，**应考虑把 `tests/` 也纳入
某个门禁**（至少定期手动扫 `tools/dev/diff_sweep.py tests/`）。

## 验证

冷编（v4.279+v4.280+v4.281 共用一次冷编后的产物）：
`build/impl/qlmc.exe`，`fmt --check` 解析通过。

| 项 | 结果 |
|---|---|
| t44_str | PE 两侧 **IDENTICAL**（rc=0，`ok t44_str`） |
| t46_json | PE 两侧 **IDENTICAL**（rc=0，`ok t46_json`） |
| s90_str_escapes（新夹具） | PE **IDENTICAL**、ELF **IDENTICAL**；11 项转义逐字节全对 |
| 改前必红 | 基线 qlmc：`r 65 114 66` / `z0 65 48 66`（应为 13 / 0）+ `assert failed: trim`，rc=1 |
| `qlmc_test` | **PASS=242 FAIL=0**（基线 240 + s90/s91 两条） |
| `std/**/*.qma -lib` | **70/71**（唯一失败 `std/park_linux`，按设计排除） |
| `tests/selfhost/s*.qma` 全量 PE 编译 | 85 个，失败集合不变（仅 `s50_syscall`） |
