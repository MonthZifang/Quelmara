# GFX-TITLE-REPORT —— elf / arm64 窗口标题（WM_NAME）

> 任务：`team_task_get task-12`（gfx elf/arm64：窗口标题 WM_NAME）。
> 工作树：`/root/Quelmara/wt-wmname`（分支 `wmname`，基于 master `b773224`）。
> 编译器：`build/qlmc.exe`（从主树复制；PE32+，md5 `97e4fc7e4d8aa40301214be6c4f24a54`）。
> 环境：Xvfb 320x200x24、qemu-aarch64、python3；**未改 VERSION**（仍 5.56.0）。

## 0. 结论

`gfx_elf_open(w, h, title, disp)` 的 `title` **不再"收了不用"**：建窗 + Map
之后依次发 `InternAtom("WM_NAME")`、`InternAtom("STRING")`、
`ChangeProperty(window, WM_NAME, STRING, format=8, title 字节)`；空标题按约定
跳过。elf 与 qemu-aarch64 arm64 两端各跑一次，由**独立纯 Python X11 客户端**
（`tests/gfx/x11_wmname.py`，不 import qlmc / std）向 X server 发
`QueryTree` + `GetProperty(WM_NAME)`，读回 `wm_name_hex=67667820776d6e616d65203536`
（= `gfx wmname 56` 的 13 个字节，type=STRING/format=8），与传入 title
**逐字节相同**；空标题端实测 `absent=True`（窗口存在但没有 WM_NAME）。

`tests/gfx_test.py`：改动前 **16 PASS / 0 FAIL / 1 SKIP** → 改动后
**17 PASS / 0 FAIL / 1 SKIP**（同一台机、同一编译器；既有 16 条全部保持 PASS，
新增 [7] 一条）。

## 1. 改动清单

### 1.1 `std/x11.qma`（纯函数，架构无关）

| 函数 | 说明 |
|---|---|
| `x11_len_intern_atom(name_len)` | InternAtom 的 `length`：`2 + pad4(name_len)/4`（含 4 字节头） |
| `x11_enc_intern_atom(p, name, name_len)` | 已有函数，本版改用上面的长度函数（行为不变），**并第一次真被建窗路径使用** |
| `x11_len_change_property(nbytes)` | ChangeProperty 的 `length`：`6 + pad4(nbytes)/4`（固定头 24 字节 = 6 字） |
| `x11_enc_change_property(p, wid, prop, typ, format, nitems, data)` | opcode 18，`mode=PropModeReplace(0)`；`format` 8/16/32；`+20` 写 **`data_len`（元素个数）**，数据从 `+24` 起；返回 `24 + pad4(nbytes)` |

口径注释全部写在函数 doc 里（含 ChangeProperty 的字段表与踩坑记录）。

### 1.2 `std/gfx_elf.qma`

* `_read_reply(fd, buf)`：读 32 字节包直到拿到 Reply（跳过 MapNotify /
  Expose / PropertyNotify 等事件）；读到 Error 包返回 `X11_ERR_PROTOCOL`。
  `InternAtom` 必须把 Reply 读走，否则它会留在 socket 里，把下一次
  `GetGeometry` 的 Reply 读错。
* `_bk_open` 第 5 步（建窗 + Map 之后）：`tlen = gfx_str_len_at(title)`
  （**不含结尾 NUL**，与 `XStoreName` 的 `strlen` 同口径）；
  `tlen == 0` 跳过；`tlen > 65500` 显式返回 `X11_ERR_TOO_BIG(-4)`
  （不写穿 256 KiB 的 I/O 缓冲）；否则 InternAtom WM_NAME / STRING 两个
  atom 后发 ChangeProperty。
* `gfx_elf_open` 的 doc 补了"title 生效"的说明。

### 1.3 判据 / 夹具

* 新增 `tests/gfx/gfx_title.qma`：开 64×48 窗口，标题常量
  `"gfx wmname 56"`（13 字节，非 4 的倍数 → 顺带压 pad 路径）；打印
  `opened/wid/title/title_len` 后用 `gfx_pump` 忙循环保持窗口存活，等独立
  客户端来读；`GFX_TITLE_EMPTY=1` 时传空标题（判 --absent）。
* 新增 `tests/gfx/x11_wmname.py`：纯 Python X11 客户端（复用
  `x11_probe.py` 的 `X11`/`recvn`），实现 `InternAtom(16)` /
  `QueryTree(15)` / `GetProperty(20)`；`--expect` 逐字节比对，
  `--absent` 判"窗口存在但没有 WM_NAME"；打印文本 + 十六进制。
* `tests/gfx_test.py` 新增 `[7] 窗口标题 WM_NAME（elf + arm64，GetProperty
  读回）`：缺 Xvfb / qemu-aarch64 时 SKIP 并写原因；实跑 elf、arm64、
  空标题三个子项。
* `tests/gfx/gfx_x11_enc.qma` 增加 `ia=` / `cp=` / `len_ia=` / `len_cp=`
  四行，[5d]（arm64 协议编码逐字节相同）从 8 行变 12 行。

### 1.4 文档

* `docs/13-gfx.md`：§ 状态头、§2.3（标题实现）、§3 支持矩阵新增"窗口标题"
  行、§3 判据计数 16→17、§4 新增 ChangeProperty 头口径、§5 第 4 条
  "未实现"改写为"已接 + 判据 + 边界"、§6 复跑命令。
* `docs/03-stdlib.md`：用 `python3 tools/dev/gen_stdlib_doc.py` 重新生成
  （78 模块 / 818 公开函数 / 591 内部函数），`check_docs.py` PASS。

## 2. 真实输出（Xvfb + qemu，逐条可复跑）

### 2.1 elf 端

```
$ wine build/qlmc.exe build tests/gfx/gfx_title.qma --target elf -o /tmp/wmn/title_elf
[qlmc] tests/gfx/gfx_title.qma -> /tmp/wmn/title_elf  (43354 字节, 子集 S12)
$ DISPLAY=:97 /tmp/wmn/title_elf        # 夹具保持窗口，等独立客户端
opened=1
wid=2097154
title=gfx wmname 56
title_len=13

$ python3 tests/gfx/x11_wmname.py --display :97 --expect "gfx wmname 56"
server: root=0x21f wm_name_atom=0x27 string_atom=0x1f expect='gfx wmname 56'
window=0x200002 format=8 type=0x1f(STRING) n_items=13 wm_name_hex=67667820776d6e616d65203536 wm_name=gfx wmname 56 match=True
# 退出码 0
```

### 2.2 arm64 端（qemu-aarch64）

```
$ wine build/qlmc.exe build tests/gfx/gfx_title.qma --target arm64 -o /tmp/wmn/title_a64
[qlmc] tests/gfx/gfx_title.qma -> /tmp/wmn/title_a64  (51002 字节, 子集 S12)
$ DISPLAY=:98 qemu-aarch64 /tmp/wmn/title_a64
opened=1
wid=2097154
title=gfx wmname 56
title_len=13

$ python3 tests/gfx/x11_wmname.py --display :98 --expect "gfx wmname 56"
server: root=0x21f wm_name_atom=0x27 string_atom=0x1f expect='gfx wmname 56'
window=0x200002 format=8 type=0x1f(STRING) n_items=13 wm_name_hex=67667820776d6e616d65203536 wm_name=gfx wmname 56 match=True
# 退出码 0（与 elf 端同一组十六进制字节）
```

### 2.3 空标题 → 跳过 ChangeProperty

```
$ DISPLAY=:97 GFX_TITLE_EMPTY=1 /tmp/wmn/title_elf
opened=1
wid=2097154
title=
title_len=0

$ python3 tests/gfx/x11_wmname.py --display :97 --absent
server: root=0x21f wm_name_atom=0x27 string_atom=0x1f expect=None
windows=1 wm_name_count=0 absent=True
# 退出码 0（arm64 侧同样 absent=True）
```

### 2.4 协议字节（[5d] elf vs arm64 逐字节相同，12 行；节选标题两行）

```
ia=1000040007000000574d5f4e414d4500
cp=12000a0001002000270000001f000000080000000d00000067667820776d6e616d65203536000000
len_ia=4,4
len_cp=10,7
```

`ia`：opcode 16 / length 4（=2+pad4(7)/4）/ name_len 7 / `WM_NAME`+1 pad。
`cp`：opcode 18 / length 10（=6+pad4(13)/4）/ wid 0x200001 / prop 0x27 /
type 0x1f / format 8 / 3 pad / **data_len=13（`+20`）** / 13 字节数据 + 3 pad。

### 2.5 全套判据（`python3 tests/gfx_test.py`）

```
== 汇总：17 PASS / 0 FAIL / 1 SKIP ==
...
PASS   [5d] arm64 X11 协议编码逐字节相同 —— 12 行 request 字节相同
PASS   [7] 窗口标题 WM_NAME（elf + arm64，GetProperty 读回） —— elf/arm64 的 WM_NAME 读回均为 wm_name_hex=67667820776d6e616d65203536（STRING，逐字节等于 title）；空标题→无 WM_NAME
```

改动前的同一命令实测是 **16 PASS / 0 FAIL / 1 SKIP**（唯一 SKIP 是既有的
"win 无显示设备不可复现"，原因未变）。

**运行稳定性说明（如实记录）**：中途有一次复跑在 `[2] win 可跑` 上超时
（`rc=-9`，120 s），同一条命令手工重跑 0.11 s、rc=0；不涉及本任务改动的
win 通路（win 夹具不 import `std/x11` / `std/gfx_elf`），判为 wine 前缀争用
导致的偶发。随后完整第三次复跑干净（上表）。没有因此修改判据或超时。

## 3. 踩坑记录：ChangeProperty 的 `data_len`（真实过程）

第一版按"20 字节固定头"写（`format` 后 3 pad 直接接数据），但 `length`
仍按 `6+pad(n)/4` 声明。现象：`gfx_hello` 直接失败，

```
gfx: x11 open failed (code=-3 err=0)      # verify_size 读到 BadLength 错误包
```

编码字节对照（同一输入）：

```
# 错误（+20 的 data_len 是 0）
cp=12000a0001002000270000001f000000080000000000000067667820776d6e616d65203536000000
# 正确（+20 的 data_len = 13 = 0x0d）
cp=12000a0001002000270000001f000000080000000d00000067667820776d6e616d65203536000000
```

根因：`ChangeProperty(opcode 18)` 的固定头是 **24 字节 = 6 字**：
`opcode/mode/length` + `window` + `property` + `type` + `format(1)` +
3 pad + **`data_len`(CARD32，偏移 +20)**，数据从 +24 起。参考
[xcbproto `xproto.xml`](https://gitlab.freedesktop.org/xorg/proto/xcbproto/-/raw/master/src/xproto.xml)
的 ChangeProperty 定义。把 `+20` 当 pad 写 0 时，server 按 `data_len=0`
算出"应有 length=6"，与声明的 10 不符 → `BadLength(16)`；该 Error 包留在
连接里，被 `gfx_elf_verify_size` 的读循环当成协议错 → `-3`。

## 4. 诚实边界（**未做到 / 未验证**）

1. **只设 `WM_NAME`（ICCCM，type=STRING）**，**没有**设 EWMH 的
   `_NET_WM_NAME`（UTF8_STRING）。Xvfb 无窗口管理器，任务验收也只要求
   两者之一。
2. **"标题栏真的显示"没有视觉证据**：本环境没有窗口管理器，判据止于
   X server 里的属性值（这与像素判据止于 `GetImage` 是同一级证据，不是
   截图级验证）。
3. **win 端 `title` 不生效**：本版 win 后端没有 HWND（wine `CreateWindowEx`
   恒 1400，见 docs/13-gfx.md §5.1），标题参数同样"收了不用"。本任务只覆盖
   elf/arm64。
4. **超长标题负向未实测**：`tlen > 65500` 的分支直接返回 `-4`，但没有写
   夹具跑过它（实际标题远小于该值）。也没有做标题截断/分段。
5. **标题按原始字节发送**，没有字符集校验/转换；非 ASCII（UTF-8 多字节）
   标题未实测。要跨 WM/桌面显示 UTF-8 应改发 `_NET_WM_NAME`（未做）。
6. **arm64 的 `sleep_ms` 不走 `nanosleep`**（与本任务无关的既有 A64 运行库
   缺口，实测见下），所以标题夹具用 `gfx_pump` 忙循环保持窗口，而不是 sleep。
   没有改 `bootstrap/qlmc/qlmc.qma`（不在本任务写范围）。
7. `docs/06-status.md` 的 AGFX 表格"未做"行仍列着"标题 WM_NAME"（本轮只按
   任务要求改 `docs/13-gfx.md`，该文件的数字属发布收口，未动）。
8. `docs/13-gfx.md` §2.3 里"传输层编号在 x86-64 与 AArch64 上相同"这句是
   更早版本留下的旧口径（实际 v5.56 已按 `target_arch()` 分支），本轮未改
   （同一份文档 §2.3 的标题段落是本轮新增，旧句不在本次判据范围）。
9. 本工作树基线（`b773224`）上 `python3 tools/dev/check_cases.py --strict
   --max-gap 108` 实测 **109** 个缺口（FAIL），与本任务无关：本任务只新增
   `tests/gfx/` 下的夹具（`check_cases` 只统计 `tests/*.qma` 与
   `tests/selfhost/*.qma`），`FINAL-GATE.md` 的 108/108 PASS 对应更晚的
   HEAD，未在本分支复现。其余相关门禁（check_docs / check_static_words /
   check_bad / check_names / check_origin / check_frame_slots /
   check_builtin_arity / check_op_names）均 PASS。

### 附：arm64 `sleep_ms` 实测（与夹具写法有关，如实登记）

```
$ wine build/qlmc.exe build /tmp/wmn/sleep.qma --target elf   -o /tmp/wmn/sleep_elf
$ wine build/qlmc.exe build /tmp/wmn/sleep.qma --target arm64 -o /tmp/wmn/sleep_a64
$ time /tmp/wmn/sleep_elf            # sleep_ms(500)
start
end
real 0m0.501s
$ time qemu-aarch64 /tmp/wmn/sleep_a64
start
end
real 0m0.006s
```

根因在代码里：`_bi_sleep_ms_elf` 固定发 `syscall(35)`（x86-64 的 nanosleep），
而 `--target arm64` 的 syscall 发射器直接把这个编号写进 x8 —— AArch64 的 35
不是 nanosleep。**本任务没有修它**（属 qlmc A64 运行库，另一个写范围）。

## 5. 复跑

```bash
# 1) 全套（缺 Xvfb/wine/qemu 时对应条目 SKIP 并写原因）
python3 tests/gfx_test.py

# 2) 手工：标题判据（先起 Xvfb）
Xvfb :99 -screen 0 320x200x24 &
wine build/qlmc.exe build tests/gfx/gfx_title.qma --target elf   -o /tmp/wmn/title_elf
wine build/qlmc.exe build tests/gfx/gfx_title.qma --target arm64 -o /tmp/wmn/title_a64
DISPLAY=:99 /tmp/wmn/title_elf &
python3 tests/gfx/x11_wmname.py --display :99 --expect "gfx wmname 56"
DISPLAY=:99 qemu-aarch64 /tmp/wmn/title_a64 &
python3 tests/gfx/x11_wmname.py --display :99 --expect "gfx wmname 56"

# 3) 空标题（跳过 ChangeProperty）
DISPLAY=:99 GFX_TITLE_EMPTY=1 /tmp/wmn/title_elf &
python3 tests/gfx/x11_wmname.py --display :99 --absent
```
