# v5.1 — `str` 的字节语义写清 + `substr` 的 UTF-8 边界编译期诊断 + lexer 列号

> **版本号说明**：原定 v4.323，因 v5.0（类型系统 BREAKING MAJOR）先落地，改号为 v5.1。

- 日期：2026-12-13
- 影响面：`tools/stage0/qlm.py`、`bootstrap/qlmc/qlmc.qma`、`docs/02-language.md`、
  `docs/03-stdlib.md`、`docs/05-toolchain.md`、`tools/dev/gen_stdlib_doc.py`、
  `tests/bad/substr_utf8_cut.qma`（新）、`tests/qlmc_test.py`

## 一、`str` 是字节串 —— 把反直觉点写到显眼处

前一版取证确认：`len("中") == 3`（字节数），`substr("中", 0, 1)` 返回 `[0xE4]`（**非法 UTF-8，无任何诊断**）。

**判断：保持字节语义**（`str` 是长度前缀字节缓冲 ABI；TLS/HTTP/gzip 全按字节切；
改字符语义是 breaking，且 `len` 会从 O(1) 变 O(n)）。这是 Go/Rust 的模型，且它是对的。

### 文档改动

| 位置 | 内容 |
|---|---|
| `02-language.md §2.3` | 新增显眼引用块：`len` = 字节数（`len("中")==3`）、`substr` / `s[lo..hi]` 按字节切、切在多字节字符中间得非法 UTF-8（字面量 + 常量下标编译期报错）、**字符级用 `std/utf8`** |
| `02-language.md §3` 类型表 `str` 行 | "按字节索引/切片，`len` 是字节数；字符级见 `std/utf8`" |
| `02-language.md §7.2` | `len` / `substr(s,lo,n)` 行写明第三参是长度、按字节 |
| `02-language.md §9` 陷阱 11 | 补 CJK 例子（`substr("中",0,1)` → `0xE4` 非法 UTF-8） |
| `03-stdlib.md §2` | 新增「`str` 是字节串」条目，指回 `02-language §2.3` |
| `gen_stdlib_doc.py` | `std/str` / `std/utf8` 的描述改成互相指向，**重新生成**（生成物不手改） |
| `05-toolchain.md` | qlmc「不支持列号」→「parser 期不带列号（lexer 期已带）」 |

> **"API 存在但文档不提" = "API 不存在"。**
> `std/utf8.qma` 有 7 个 pub 函数（`utf8_count` / `utf8_slice` / `utf8_valid` / `utf8_to_chars` …），
> v1.29 就有、`t75_utf8` 有 20+ 断言 —— 但 `02-language.md` 从没提过它。

## 二、`substr` 的 UTF-8 边界编译期诊断（**零运行时成本**）

只在**字面量 + 整型常量**时可静态判定：

```quelmara
substr("中", 0, 1)      // 编译期报错：切在多字节字符中间
```

| 侧 | 实现 |
|---|---|
| stage-0 | `qlm.py` 新增 `_utf8_cut_inside` / `substr_literal_utf8_cut`，在 `parse_primary` 的普通调用返回前判定 |
| qlmc | `qlmc.qma` 新增 `_utf8_cont` / `_utf8_cut_inside` / `_check_substr_lit`，由 `_call_node` 在 `E_CALL` 时调用 |

**`_lower_builtin` 帧零改动**（守住 416 槽）；`_call_node` 仅多一个 `line` 形参。
按 RFC 3629 合法序列判断切点；**非法字节按 1 字节计**（不误报 `\xE4`）；越界留给运行期。

**消息两侧逐字节一致**（CLI 前缀各留）：
```
line N: substr 切在多字节 UTF-8 字符中间（字节 lo..end），字符级切片请用 std/utf8
```

实测：`substr("中",0,1)` / `substr("中",2,1)` / `const S="中"; substr(S,0,N)` 两侧都拒绝且消息体相同；
合法边界（`0..3`、`3..6`、`a中b` 的 `0..4`）与运行期变量两侧都放行。

## 三、lexer 期列号（parser 期仍只有行号）

**只在 lexer 内部**：qlmc `lex` 加 1 个 `col` 局部（`_lex_fstr` 多一个 `col` 形参）；
stage-0 `tokenize` 内部用 `line_start` 算列。**`Tok` / `Node` / `P` 结构完全没动。**

7 条 qlmc lexer 消息全部带列号（f-string 3 + lex 3 + dead helper 1）；stage-0 对应 3 条。
字符串未闭合两侧都报**开引号**位置；qlmc 的 lexer 措辞同时统一成 stage-0 口径。

**文件名没做（如实登记）**：qlmc 有 **135 处** `eprint("qlmc: ...") + exit(2)` 直接退出，
只有部分走 `_die`；只改 stage-0 CLI 会破坏刚建立的两侧 stderr 一致性。**建议单开一版做全局诊断上下文。**

## 四、合并冲突的解法（值得记）

本分支基于旧基线，与 v5.0 在 `qlm.qma` 的 5 处冲突**是同一个问题**：

> v5.0 发现 **`ExitProcess` 在 lowering 深调用链上稳定挂死**（诊断打印了、`rc=124` 自旋），
> 把 4 处裸 `exit(2)` 改成了 `_die(2)`（`TerminateProcess`）。
> 而本分支基于旧基线，仍是 `exit(2)` + 新增列号。

**解法：取列号新版，但把 `exit(2)` 换回 `_die(2)`。** 两个改动互补，不是二选一。

## 五、验收

| 判据 | 结果 |
|---|---|
| `qlmc_test` | **PASS=314 FAIL=0**（新增 3 条） |
| `std -lib` coverage | **72/72 PASS**（平台专用 1 个排除 → 72/73） |
| `bootstrap --strict` | `[2]` **102/102** + `[2.5]` PASS + **`[3]` 不动点 PASS 9.1 s** |
| `check_bad` | **78/78 PASS**（含新增 `substr_utf8_cut.qma`） |
| `parallel_j4_gate --runs 100` | **100/100** |
| 文本门禁 | `check_docs` / `check_names` / `check_origin` / `check_cases --strict` 全 PASS |
