# ET_EXEC → ET_DYN 对照实验（Quelmara aarch64 旧后端）

> 配套脚本：`tools/dev/pie_probe.py`；主判定见
> [`A64-PIE-MIGRATION.md`](A64-PIE-MIGRATION.md)。
> 本文只回答「**只改 e_type、代码不动会坏多少**」，与「改编译器用 ADRP+ADD」
> 是两条独立证据链：前者证明旧产物不可直接迁，后者证明迁移代价小。

> 生成脚本：`tools/dev/pie_probe.py`（可复现；不修改编译器、不 commit）。所有产物在 `build/pie/`。

## 0. 环境

| 项 | 值 |
|---|---|
| 仓库 / 分支 | `/root/Quelmara/wt-pie` @ `5b2e238`（分支 `pie`） |
| qemu | `qemu-aarch64 version 10.2.1 (Debian 1:10.2.1+ds-1ubuntu3.4)` |
| binutils | `GNU readelf (GNU Binutils for Ubuntu) 2.46` |
| 源程序 | `probe_min.qma`（打印字符串 + static_word 全局读写 + 一次函数调用） |
| 产物 | `probe_min.elf`，11757 字节；code=10148 B，data=1489 B |

## 1. 源程序与编译命令（可复现）

```quelmara
// probe_min.qma — PIE 实验最小源程序
// 覆盖三类绝对地址使用点：
//  1) 字符串字面量（全局数据区，走 movz/movk 绝对地址）
//  2) static_word(63) 全局字槽读写（movaddr/ga -> movz/movk）
//  3) 一次普通函数调用（BL，PC 相对）
module probe_min

fn add3(a: int) -> int {
    return a + 3
}

fn main() {
    let g = static_word(63)
    mem_store64(g, 0, 41)
    let v = mem_load64(g, 0)
    let r = add3(v)
    print("pie-probe value=" + r.to_str())
}
```

```bash
python3 tools/stage0/qlm_cli.py build build/pie/probe_min.qma \
    --target arm64 -o build/pie/probe_min.elf --no-cache
# 仅改 ELF header 的 e_type（offset 0x10，2 字节 LE）：2 (ET_EXEC) -> 3 (ET_DYN)
python3 - <<'EOF'
import struct
d = bytearray(open('build/pie/probe_min.elf','rb').read())
struct.pack_into('<H', d, 16, 3)
open('build/pie/probe_min_dyn.elf','wb').write(d)
EOF
```

这就是全部改动：**2 个字节**，代码、数据、程序头一个字节没动。

## 2. 产物结构（ET_EXEC）

```text
ELF Header:
  Magic:   7f 45 4c 46 02 01 01 00 00 00 00 00 00 00 00 00 
  Class:                             ELF64
  Data:                              2's complement, little endian
  Version:                           1 (current)
  OS/ABI:                            UNIX - System V
  ABI Version:                       0
  Type:                              EXEC (Executable file)
  Machine:                           AArch64
  Version:                           0x1
  Entry point address:               0x400078
  Start of program headers:          64 (bytes into file)
  Start of section headers:          0 (bytes into file)
  Flags:                             0x0
  Size of this header:               64 (bytes)
  Size of program headers:           56 (bytes)
  Number of program headers:         1
  Size of section headers:           0 (bytes)
  Number of section headers:         0
  Section header string table index: 0
```

```text
Elf file type is EXEC (Executable file)
Entry point 0x400078
There is 1 program header, starting at offset 64

Program Headers:
  Type           Offset             VirtAddr           PhysAddr
                 FileSiz            MemSiz              Flags  Align
  LOAD           0x0000000000000000 0x0000000000400000 0x0000000000400000
                 0x0000000000002ded 0x0000000000002ded  RWE    0x1000
```

- 只有一个 `PT_LOAD`，flags=`RWE`，vaddr=0x400000，入口 **0x400078**。
- **没有 section header、没有符号表、没有 PT_DYNAMIC**（`readelf -d`：`There is no dynamic section in this file.`）。
- 因此这就是一个“裸”静态 ELF：没有任何重定位信息可供加载器修正。

## 3. 反汇编统计：绝对地址模式

代码区 2537 条指令（10148 B）：

| 模式 | 条数 | 说明 |
|---|---:|---|
| `movz` | 418 | 64 位立即数窗口的第 1 条 |
| `movk` | 1254 | 每个窗口 3 条（hw=1/2/3） |
| **movz+3×movk 4 字窗口** | **418** | 占 1672 条指令 = 65.9% |
| **其中值落在镜像内（绝对地址）** | **48** | 就是这次要数的“地址点” |
| 其中普通 64 位常量（非地址） | 370 | 如 0x20000000、0xcccccccccccccccd、-8、-1 |
| `adrp` | 0 | 旧后端根本没用 PC 相对页寻址 |
| `adr` | 0 | 同上 |
| `ldr` literal | 0 | 同上；`ldr` 全是基址+偏移形式 |
| `b` / `bl` | 25 / 1 | 分支本来就是 PC 相对，不受 load bias 影响 |
| `svc` | 27 | 系统调用入口 |

**结论：镜像内所有绝对地址都只由 movz+movk 物化；0 条 adrp/adr/literal load。**

注：源码里的 `add3` 被默认优化内联，所以整个二进制只有 `_start` 调 `main` 的 1 条 `bl`（PC 相对，不需要修）。

48 个地址点按目标对象分组：

| 目标地址 | 点数 | 对象 |
|---|---:|---|
| `0x40282c` | 1 | static_word 槽块 (1024B) |
| `0x402c2c` | 1 | 用户字符串 "pie-probe value=" |
| `0x402c45` | 5 | 字符串字面量 '\n' |
| `0x402c47` | 1 | 字符串字面量 '-' |
| `0x402c49` | 1 | 字符串字面量 'true' |
| `0x402c4e` | 1 | 字符串字面量 'false' |
| `0x402c54` | 1 | 零初始化全局/暂存 (32B) |
| `0x402c74` | 5 | 字符串字面量 'quelmara: heap_limit_mb e...' |
| `0x402caa` | 10 | 堆状态全局字 (8B) |
| `0x402cb2` | 15 | 堆状态全局字 (8B) |
| `0x402cba` | 5 | 堆状态全局字 (8B) |
| `0x402dd2` | 1 | 字符串字面量 "true" |
| `0x402ddf` | 1 | 字符串字面量 "false" |

第一个地址点（static_word 槽块基址）的原指令 / 修复后指令：

```text
40010c:	d2850591 	mov	x17, #0x282c                	// #10284
  400110:	f2a00811 	movk	x17, #0x40, lsl #16
  400114:	f2c00011 	movk	x17, #0x0, lsl #32
  400118:	f2e00011 	movk	x17, #0x0, lsl #48
```

改成 PC 相对后（保持 4 字 = 16 字节长度不变，后两条填 NOP）：

```text
40010c:	d0000011 	adrp	x17, 0x402000
  400110:	9120b231 	add	x17, x17, #0x82c
  400114:	d503201f 	nop
  400118:	d503201f 	nop
```

## 4. ET_EXEC 基线：qemu 实跑

```text
$ qemu-aarch64 build/pie/probe_min.elf
pie-probe value=44
rc=0
```

```text
$ qemu-aarch64 -strace build/pie/probe_min.elf
373510 mmap(NULL,536870912,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0) = 0x00007c05d4000000
373510 write(1,0xd4000040,18) = 18
373510 write(1,0x402c45,1) = 1
373510 exit(0)
```

## 5. 只改 e_type（ET_DYN）

`readelf -h`：`Type: DYN (Shared object file)`，入口仍是 `0x400078`；程序头完全没变。

```text
$ qemu-aarch64 build/pie/probe_min_dyn.elf
rc=139
--- SIGSEGV {si_signo=SIGSEGV, si_code=1, si_addr=0x0000000000402a24} ---
qemu: uncaught target signal 11 (Segmentation fault) - core dumped
```

**没有发生任何系统调用**：`-strace` 只打印 SIGSEGV 就退出。

```text
--- SIGSEGV {si_signo=SIGSEGV, si_code=1, si_addr=0x0000000000402a24} ---
qemu: uncaught target signal 11 (Segmentation fault) - core dumped
```

- 最后执行的指令（链接地址 `0x400144`）：`400144:	f8307940 	str	x0, [x10, x16, lsl #3]`；
- 故障地址 `si_addr=0x402a24` = `static_word(63)` 槽的**链接时绝对地址**（0x40282c + 63×8 = 0x402a24）；
- 此时实际 load bias 是多少？qemu `-d page` 的日志给出答案：

| 运行 | qemu `entry` | 推算 load bias |
|---|---:|---:|
| #1 | `0x74a63f129078` | `0x74a63ed29000` |
| #2 | `0x79fd091b6078` | `0x79fd08db6000` |
| #3 | `0x7742d7fdd078` | `0x7742d7bdd000` |

`-d page` 摘录（一次 ET_EXEC、一次 ET_DYN）：

```text
ET_EXEC:
  entry 0x400078
ET_DYN: 
  entry 0x74a63f129078
```

ET_EXEC 的段映射在 0x400000，ET_DYN 的段被 qemu 映射到高地址；代码里的 0x402xxx 绝对地址全部指到未映射区。

## 6. setarch -R 关 ASLR：仍然跑不起来

```text
$ setarch -R qemu-aarch64 build/pie/probe_min_dyn.elf
rc=139
--- SIGSEGV {si_signo=SIGSEGV, si_code=1, si_addr=0x0000000000402a24} ---
qemu: uncaught target signal 11 (Segmentation fault) - core dumped
```

连续 3 次 `setarch -R` 的 `-d page` entry：

```text
entry 0x7ffff7f73078  -> bias 0x7ffff7b73000
entry 0x7ffff7f73078  -> bias 0x7ffff7b73000
entry 0x7ffff7f73078  -> bias 0x7ffff7b73000
```

关掉 ASLR 后 load bias **固定但非零**（本例 `0x7ffff7b73000`），所以 ET_DYN 依旧在 `0x402a24` 上 SIGSEGV。结论是失败来自 **load bias 本身**，不是随机化；关 ASLR 不会“偶然能跑”。

## 7. 走到内核边界：EFAULT（第二个探针）

`print()` 会先解引用字符串字面量，所以纯 hello 程序在 ET_DYN 下也是先 SIGSEGV（`probe_str`：rc=139，si_addr=0x401b2c；最后执行 `0x4000c8`：`4000c8:	38696940 	ldrb	w0, [x10, x9]`；仍无 syscall。ET_EXEC 基线 stdout='hello from ET_DYN\n'）。把同一个字符串指针直接交给 `write(2)`，就能看到内核返回 EFAULT：

```quelmara
// probe_syscall.qma — 把编译器发射的字符串绝对地址直接交给 write(2)
// 目的：让 ET_DYN 下失效的绝对地址走到内核边界，观察 EFAULT（而不是用户态 SIGSEGV）
module probe_syscall

fn main() {
    let p = "hello from ET_DYN"
    // aarch64: write = 64, exit = 93
    syscall(64, 1, p, 18)
    syscall(93, 0)
}
```

```text
$ qemu-aarch64 build/pie/probe_syscall.elf      # ET_EXEC
rc=0  stdout='hello from ET_DYN\x00'  # 18 字节，含结尾 NUL，无换行

$ qemu-aarch64 -strace build/pie/probe_syscall_dyn.elf   # ET_DYN
373621 write(1,0x401b14,18) = -1 errno=14 (Bad address)
373621 exit(0)
```

注意最后是 **rc=0**、stdout 为空：`write` 的 -EFAULT 被忽略，进程“正常退出但什么都没输出”。这是比 SIGSEGV 更危险的失败形态。

## 8. 逐点最小修复：修了几处才跑通

修复方法：对每个地址点，把 `movz+3×movk`（4 字，16 B）原地改写成 `adrp+add+nop+nop`（同样 4 字，长度不变，无需挪代码/重算分支）：

```text
adrp xD, page(target)     ; PC 相对页基址
add  xD, xD, #lo12(target)
nop
nop
```

然后用 `qemu-aarch64 -one-insn-per-tb -d cpu,nochain` 记录执行轨迹，每次只修“本次故障对象对应、且最后执行过”的那一个点，重跑。直到 stdout 与 ET_EXEC 逐字节一致且 strace 无 EFAULT 为止。

| 步骤 | 修前失败 | 故障地址 | 修复的点 | 点的目标 | 目标对象 |
|---:|---|---:|---:|---:|---|
| 1 | SIGSEGV | `0x402a24` | `0x40010c` | `0x40282c` | static_word 槽块 (1024B) |
| 2 | SIGSEGV | `0x402caa` | `0x4001b4` | `0x402caa` | 堆状态全局字 (8B) |
| 3 | SIGSEGV | `0x402caa` | `0x40028c` | `0x402caa` | 堆状态全局字 (8B) |
| 4 | SIGSEGV | `0x402cb2` | `0x4002b0` | `0x402cb2` | 堆状态全局字 (8B) |
| 5 | SIGSEGV | `0x402cb2` | `0x4002e4` | `0x402cb2` | 堆状态全局字 (8B) |
| 6 | SIGSEGV | `0x402cba` | `0x40030c` | `0x402cba` | 堆状态全局字 (8B) |
| 7 | SIGSEGV | `0x402cb2` | `0x400450` | `0x402cb2` | 堆状态全局字 (8B) |
| 8 | SIGSEGV | `0x402c2c` | `0x400168` | `0x402c2c` | 用户字符串 "pie-probe value=" |
| 9 | SIGSEGV | `0x402caa` | `0x40099c` | `0x402caa` | 堆状态全局字 (8B) |
| 10 | SIGSEGV | `0x402cb2` | `0x400ad0` | `0x402cb2` | 堆状态全局字 (8B) |
| 11 | SIGSEGV | `0x402cba` | `0x400af8` | `0x402cba` | 堆状态全局字 (8B) |
| 12 | SIGSEGV | `0x402cb2` | `0x400c3c` | `0x402cb2` | 堆状态全局字 (8B) |
| 13 | EFAULT | `0x402c45` | `0x400dfc` | `0x402c45` | 字符串字面量 '\n' |

**结果：13 个地址点。** 其中：

- 用户源码直接产生的只有 **2 个**：`static_word(63)` 块基址、字符串 `"pie-probe value="`；
- 另外 **11 个**来自被内联的运行库（`__alloc` / `__str_concat` / `__print_cstr` 的堆状态字与换行字面量）。
- 前 12 个修完时程序已经 **rc=0**、打印出 `pie-probe value=44`，但少了换行——第 13 个点（换行字面量）仍以 EFAULT 静默失败：

```text
$ qemu-aarch64 build/pie/fix12.elf
rc=0  stdout='pie-probe value=44'
$ qemu-aarch64 -strace build/pie/fix12.elf
373598 mmap(NULL,536870912,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0) = 0x00007514b4000000
373598 write(1,0xb4000040,18) = 18
373598 write(1,0x402c45,1) = -1 errno=14 (Bad address)
373598 exit(0)
```

第 13 个点修完后：

```text
$ qemu-aarch64 build/pie/fix13.elf
pie-probe value=44
rc=0
$ qemu-aarch64 -strace build/pie/fix13.elf
373596 mmap(NULL,536870912,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0) = 0x00007aaf90000000
373596 write(1,0x90000040,18) = 18
373596 write(1,0xc0f1dc45,1) = 1
373596 exit(0)
```

每个点的工作量：**16 字节 / 4 条指令的机械改写**。13 点 = 208 字节；不需要改程序头，也不需要重定位表——前提是你能**定位**这些窗口。

## 9. 全量修复 48 点（验证“地址点就是这些”）

把静态扫描出的 48 个窗口全部改写后，同一个 ET_DYN 文件在 5 次不同 load bias 下都输出与 ET_EXEC 完全一致：

```text
$ qemu-aarch64 -d page build/pie/allfix.elf   # 5 次
entry 0x71cc78ba3078  rc=0  stdout='pie-probe value=44\n'
entry 0x7ca77c039078  rc=0  stdout='pie-probe value=44\n'
entry 0x7a1597c5f078  rc=0  stdout='pie-probe value=44\n'
entry 0x7467d4f1b078  rc=0  stdout='pie-probe value=44\n'
entry 0x7003e5603078  rc=0  stdout='pie-probe value=44\n'
```

修复后反汇编自检：`adrp` 从 0 变 48，`add` 相应增加；镜像内地址型 movz/movk 窗口从 48 变 **0**；其余 **370** 个常量窗口原样保留。这说明：**这个二进制里所有会随 load bias 失效的点，恰好就是这 48 个 movz/movk 地址窗口**，没有漏网。

## 10. 结论（量化）

1. **改 e_type 后立刻坏的点：1 个就够致命。** 本程序第一条全局写（`static_word(63)`，链接地址 0x402a24）在 ET_DYN 下直接 SIGSEGV，**一个系统调用都没发生**。
2. **执行路径上共有 13 个绝对地址点必须修**，才能恢复到与 ET_EXEC 逐字节一致的输出；只修 12 个时 rc=0、输出少一个换行、strace 里`write(...)= -1 errno=14`，属于静默错误。
3. **静态共有 48 个地址点**（全部是 movz+3×movk，16 B/点，共 768 B）；其余 370 个 movz/movk 窗口是普通常量，不能无脑改。
4. **每个点的工作量**：16 B 的 4 字窗口改写成 `adrp+add+nop+nop`，纯机械；难点在定位（当前 ELF 无 section/symbol/reloc，`objdump -d` 都因为无 section 而拒绝工作，只能按 PT_LOAD 反汇编）。
5. **关 ASLR 无用**：`setarch -R` 只把 load bias 固定成 `0x7ffff7b73000`（非零），仍在同一地址 SIGSEGV。失败确系 load bias。

### 边界说明

- 这是 **qemu-user 的 ET_DYN 装载实验**：文件里没有 `PT_DYNAMIC`、没有解释器、没有重定位表；qemu 仍按 ET_DYN 选择非零 load bias，足以复现“代码按链接地址写死”的问题。
- 真 PIE 还需要编译器在发射期用 `adrp/add` 或保留重定位、并让加载器修正；本实验只回答“只改 e_type、代码不动会坏多少”。
- 所有数字来自本机实测；脚本失败步骤（若有）会直接抛错，不伪造。

## 附：产物

- `build/pie/probe_min.qma` / `probe_min.elf` / `probe_min_dyn.elf`
- `build/pie/fix1.elf` … `fix13.elf`（逐点修复中间产物）
- `build/pie/allfix.elf`（48 点全量修复）
- `build/pie/probe_str*.elf`、`build/pie/probe_syscall*.elf`（对照探针）
