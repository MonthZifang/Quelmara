# v4.250 — 越界冷路径是自旋死循环，stage-0 是 fail-fast

- 日期：2026-12-10
- 任务：**第一阶段「统一核心」** —— 扫内建/语言特性的语义分叉。
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`、
  新夹具 `tests/selfhost/s63_strconst.qma` / `s64_boundsfail.qma`、
  新工具 `tests/one_diff.py`、`tests/run_native_tests.sh`。

## 发现

一条 `s52_rtelf` 的失败暴露了两个独立缺陷。先是跑无参形式：

```
$ ./s52_rtelf.elf              # 不给命令行参数
  stage-0: 输出若干行后 "quelmara: index out of bounds (fail-fast)" / rc=1
  qlmc  : 输出若干行后 挂死（timeout 20 杀不掉）/ rc=124
```

`args()` 为空时 `a[0]` 越界。stage-0 打诊断退 1，qlmc **自旋死循环**。

### 缺陷 1：`_vec_check` 冷路径是 `JMP 自己`

v4.42 为省体积把冷路径从 `CONST+EXIT` 两条压成 `JMP 自己` 一条，注释写：

> 自旋在越界时死循环（正确程序不会越界），比 EXIT 更安全（不写脏内存）。

**这个判断两条硬伤**：

1. **与 stage-0 分叉**。native 后端越界一律"打诊断 + `exit(1)`"。
   qlmc 挂死，退出码是超时 124 而不是 1 —— `tests/one_diff.py` 直接报 DIVERGE。
2. **调试黑洞**。越界是**用户程序错误**，最需要看到诊断；死循环给的是
   100% CPU 与零输出。

**"不能写脏内存"这个顾虑不存在**：冷路径在越界分支最前面，`exit(1)`
之前没有任何内存写。真正提供保护的是"越界就停"，停的方式不影响结果。

### 缺陷 2（同时修）：`_prescan_consts` 抢在保留串占位之前

写 `const S = "hi"` 时**编译器自己**崩在 `vec index out of bounds`。
根因：`_prescan_consts` 在 `parse` **之前**跑，把 `"hi"` 顶到串表下标 0；
而 `parse` 开头的保留串占位用 `len(strs) == 0` 判"是不是第一次" ——
此时为假，**五个保留串一个都没占位**。`SID_TRUE=0` 指向了 `"hi"`，
`SID_FALSE=1` 直接越界。

修法：把占位提到 `build` 里 `strs` 一分配就做（`_seed_reserved_strs`），
比任何 prescan 都早。

## 做法

抽出 `_bounds_fail_ir`（`OP_LEA` 取保留串 + `OP_ARG` + `OP_CALLRT RT_EPRINT`
+ `OP_EXIT 1`），四条冷路径共用：

- vec 下标 `a[i]`
- 定长数组 `[N]T`
- 切片 `[lo..hi]`
- str 下标 `s[i]`

**热路径一条指令没变** —— 冷路径本来就在函数体外，`RT_EPRINT` 是 `CALL`，
只出现在死路上。

### 坑：消息有两条，不能合并

第一版把四条冷路径统一成一条 `index out of bounds`，`t_oob`
（`vec[int][5]`）立刻报 DIVERGE：

| 路径 | native 后端 | 消息 |
|---|---|---|
| 定长数组 / 切片 / str / `arg(i)` | `__bounds_fail`（`qlm_native.py:6953`） | `index out of bounds` |
| **vec 下标** / `.get()` / `.set()` | `__vec_fail`（`qlm_native.py:7787`） | `vec index out of bounds` |

vec 下标走后者，是因为 native 把 `a[i]` **降级成 `.get(i)`**
（`qlm_native.py:1706` 注释写明"降级同 .get(i)：__vec_get 自带越界
fail-fast"）。所以保留串是**两条**（`SID_BOUNDS_FAIL` / `SID_VEC_FAIL`）。

`sub` 参数仍保留（1 = 源码写的是 `a[i]`，0 = 写的是 `.get()/.set()`），
但只服务将来区分诊断渠道，当前不影响消息。

## 验证

| 项 | 结果 |
|---|---|
| 定长数组下标越界 | `index out of bounds` + rc=1 |
| 切片下标越界 | `index out of bounds` + rc=1 |
| str 下标越界 | `index out of bounds` + rc=1 |
| vec 下标越界 | `vec index out of bounds` + rc=1 |
| `s52_rtelf`（原挂死） | 两侧**逐行一致**（rc=1） |
| 新夹具 `s63_strconst`（18 行） | 两侧**逐行一致** |
| 新夹具 `s64_boundsfail`（4 组） | 两侧**逐行一致** |
| `run_native_tests.sh` | **PASS=161 FAIL=0** |
| `irdump_test.py` | **PASS=8 FAIL=0**（新增 IAT 名字对齐检查）|
| `qlmc_test.py` 差分 | **PASS=142 FAIL=0** |
| `bootstrap_test.py` 不动点 | **PASS**（1031168 B，58/58 组） |
| `fs_mkdir` / `fs_remove` PE 侧 | 幂等 / 成功 / 删不存在返 -1，6 项实测全对 |
| `run_win_tests.py`（Linux 上跑） | PASS=99 FAIL=1 —— 唯一 FAIL 是 `encoding_diag_test.py` 直接 spawn PE 报 `Exec format error`，**既有环境限制**（该套件 CI 只在 windows-latest 跑）；与本次改动无关 |

`tests/one_diff.py` 是本版新加的一键差分工具：单夹具秒级回路，
配合 CI 里几分钟的整套差分使用。

## 顺带发现的真分叉（未修，已登记 §7.52）

native 后端的 `args()` 返回**切片 `[]str`**（`qlm_native.py:1163`
`lower_args` → `make_slice`），qlmc 硬编码成 **`vec[str]`**（`qlmc.qma:1337`）。

两者在 `len()` / `args()[i]` / 迭代上行为一致，只有越界消息不同
（切片 `__bounds_fail`、vec `__vec_fail`）—— 本版修 fail-fast 时才暴露。

**为什么不顺手改**：改 qlmc 会牵动 `_vtypes_str` 那套"parse 期预登记
vec[str] 元素类型"的机制（slice 不需要，但删掉预登记会波及自举链的
其他类型推导），属**类型系统改动**而不是收分叉。单独评估更稳妥。

## 顺带发现的第三处缺陷：IAT 名字表少一项，ws2_32 整组错位

扫 `_lower_builtin` 帧上限时读到 `_iat_names_str`，顺手数了一遍：

```
名字表 33 项（0..32），但常量 I_CONNECT = 33（= 第 34 个槽）
```

`_iat_names_str` 的注释白纸黑字写着：

> **顺序必须与 `build_rdata` 里 `iat.set(...)` 的顺序一致**

v4.233 给 `write_text` 加 PE 侧时新增了 `I_WRITEFILE = 18`
（`iat.set(I_WRITEFILE, rdata_rva + iatb.get(0) + 128)`），但**忘了往名字表里
插 `"WriteFile"`**。于是：

| 槽 | 真实 API | 名字表显示 |
|---|---|---|
| 18 | `WriteFile` | `WSAStartup` |
| 19 | `WSAStartup` | `socket` |
| … | … | 整组错位一位 |
| 33 | `connect` | （越界，空串） |

**为什么一直没被发现**：这张表**只影响诊断文本**，不影响代码生成 ——
任何逐字节/逐行的差分测试都抓不到。它的两个消费者是
`irdump` 的 `imm=N(名字)` 显示（`qlmc.qma:16297`）和 v4.236 的 ELF 门禁
点名（`_fail_iat_on_elf`，`qlmc.qma:15119`）。后者尤其要命：门禁的全部
价值就是**准确说出是哪个槽漏了 ELF 分支**，报错槽位就是功亏一篑。

这与 v3.46 是一次**同类事故**：当年把 `I_CREATE(4)` 当成 `CreateFileA` 用
（其实它是 `CreateThread`），因为 dump 只显示编号，耗掉 40 轮才定位；
v3.49 加名字表**就是为了防这个**。名字表自己失准，那层防护就空了。

### 修法与判据

名字表插入 `"WriteFile"`（`ReadFile` 之后，与 `_reg_k32b` 的 push 顺序一致），
`IAT_NAME_N` 33 → 34。

`tests/irdump_test.py` 新增静态检查 `check_iat_names`，四条不变量：

1. 名字表项数 == `IAT_NAME_N`；
2. **名字表项数 == `I_USER`**（内置槽总数）—— 这条最直接地抓住了原 bug
   （33 项 vs `I_USER = 34`）；
3. `I_*` 常量在 `0..I_USER-1` 上**稠密无空槽**、无两常量占同槽；
4. 密集区内每个名字非空。

**第一版判据写错了**：加了"名字表禁止重复项"，结果把正确的表判红 ——
`WriteFile` 本来就出现两次（槽 1 的 `I_WRITE` 给 `print`、槽 18 的
`I_WRITEFILE` 给 `write_text`，是两个不同的 IAT 项、同一个符号名）。
判据要贴实现，不能凭直觉。

**另一个顺带修的**：`irdump_test.py` 原来直接 `subprocess.run([QLMC, ...])`，
在 Linux 上 exec PE 报 `Exec format error` —— 也就是说这个测试**从来没在
Linux 上跑过**，新加的检查才会一直不执行。补了与 `bootstrap_test.py` 同款的
`_exe_runner`（Linux 上走 wine，`binfmt_misc` 的 `MZ` handler 会重复
`argv[0]`，必须显式包一层）。

反向验证：把名字表改回 33 项、`IAT_NAME_N` 改回 33，检查当场报
`名字表 33 项，但内置槽共 I_USER=34 个`；恢复后 `PASS=8 FAIL=0`。

## 又一处：`I_USER` 参与槽位循环，追加槽位会静默覆盖

给 `fs_mkdir` / `fs_remove` 补 PE 侧时撞上的，比 IAT 名字表更凶 ——
**编译通过、运行期跳到地址 0**。

`build_rdata` 里 ws2_32 的槽位填充是：

```
while wi < I_USER - I_WSASTART {
    iat.set(I_WSASTART + wi, rdata_rva + iatb.get(3) + wi * 8)
}
```

`I_WSASTART = 19`、原 `I_USER = 34` → 循环 15 次，正好覆盖 `I_WSASTART..I_CONNECT`
（19..33）。**它是"碰巧"对的**：式子写的是"从 I_WSASTART 到内置槽末尾"，
之所以等于 ws2 槽数，只是因为当年 `I_USER` 恰好是 `I_CONNECT+1`。

本次在 ws2 组之后追加 `I_CREATEDIR = 34` / `I_DELETEFILE = 35`、`I_USER` 抬到
36 之后，这个循环变成跑 17 次，把 34/35 两个新槽**覆盖成 ws2 组越界地址**。
症状：`iat[34]` 实测 0x22E0（rdata 里紧接 ILT 的空洞区），运行期
`call [rip+0x7d3]` 读到 0 → `page fault on execute access to 0x0`。

**排查过程本身值得记**：`irdump` 显示 `CALLIAT imm=34(CreateDirectoryA)`
一切正常，导入表也正确（ILT/IAT 都有 CreateDirectoryA），只有反汇编能看到
call 目标指向一个非 IAT 的地址。最后靠临时加一条 `dumpiat` 命令把
`iat[34]` 打出来才对上 —— **静态检查（irdump / objdump -p）都看不出
"运行时表被后续代码覆盖"这类问题**。

### 修法

引入 `I_WSA_N = I_CONNECT - I_WSASTART + 1`，槽位循环改用它：

```
while wi < I_WSA_N { ... }
```

这样"ws2 组有多少槽"与"内置槽总数"解耦，以后再往末尾追加内置槽不会
反过来影响 ws2 的填充次数。

### 为什么要追加到 ws2 之后而不是插在 kernel32 组里

kernel32 组的 IAT 偏移在 `iat.set` 里是**写死**的（`+0/+8/.../+128`）。
在 `I_WRITEFILE(18)` 之后插两个槽，`WSAStartup..connect` 整组后移，
15 行 `iat.set` 全要跟着改。追加到末尾只需加两行，且组内偏移
（136/144）连续。代价就是上面那个循环陷阱 —— 已用 `I_WSA_N` 拆掉。

### `fs_mkdir` 的 PE 幂等语义

`docs/02-language.md` 写明 "mkdir 幂等：已存在也返回 0"，ELF 侧靠
`-EEXIST(-17)` 判定。PE 侧 `CreateDirectoryA` 在"已存在"时返回 0（失败），
不区分原因。

不新增 `GetLastError` 槽，改用已有的 `GetFileAttributesA`：

* `CreateDirectoryA` 非 0 → 建成，返 0；
* 否则 `GetFileAttributesA`：**不是** `INVALID_FILE_ATTRIBUTES(-1)` → 路径
  已存在 → 返 0；是 -1 → 真失败 → 返 -1。

语义比"只认已存在的目录"略宽（同名文件也返 0），但 ELF 侧的 `-EEXIST`
同样不区分目录/文件，两侧一致。

## 剩余的同类

`chan[T]` / `select` 仍缺（`07-gaps.md` §4.8，要新类型码 + 运行库）。
`args()` 的 slice/vec 类型分叉见 §7.52。