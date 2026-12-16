# F64-ELF-TEST-FIX —— `tests/f64_elf_test.py` 的 A64 判据假红（qemu 未拿到可执行位）

> 目标锚：`goal-418dd742`「所有 bug / 漏洞 / 缺陷全部修复」。
> 性质：**测试脚本自身缺陷**（不是编译器/std 缺陷）。修前该脚本在合入态恒红，修后全绿。
> 独立 worktree `/root/Quelmara/wt-f64elfix`（分支 `f64elfix`，基于 master `5e3293c4`）。
> 编译器：主树 `build/qlmc.exe`，md5 `0a3e920a264520083c174bac3a8f9b7f`（与 HEAD 源码自举不动点一致）。

## 1. 症状（修前实测）

```bash
cd /root/Quelmara/Quelmara
python3 tests/f64_elf_test.py --qlmc build/qlmc.exe
```

真实输出结尾：

```text
  [PASS] arm64 无 M30 字面量拒绝 —— 编译通过
  [FAIL] arm64 qemu 实跑 stdout == GOLDEN —— rc=1

== 汇总：13 项通过 / 1 项失败 / 0 项跳过 ==
exit 1
```

同一时刻 ELF/PE/stage-0/IR 四项判据全部通过，只有 A64 qemu 一项红。**但 A64 程序本身是好的**：

```bash
$ qemu-aarch64 build/f64_elf/f64_elf.a64          # 产物权限 0644（qlmc 默认）
rc=1   stdout=0B   stderr=0B
$ chmod +x build/f64_elf/f64_elf.a64
$ qemu-aarch64 build/f64_elf/f64_elf.a64
rc=0   stdout=201B                                # 与脚本内 GOLDEN 等长（201B）
```

## 2. 根因

`qemu-aarch64` 对**没有可执行位**的 user-mode ELF 直接拒绝启动，且**静默**返回 1
（stdout/stderr 都是 0 字节），看起来像"A64 运行时 rc=1"，实际程序一条指令都没跑。

`tests/f64_elf_test.py` 的 A64 段（第 268–283 行）在编译成功后**漏了 chmod**：

- x86 两目标（第 217 行）与 stage-0 native（第 250 行）都有 `os.chmod(out, 0o755)`；
- A64 产物 `build/f64_elf/f64_elf.a64` 没有 → qemu 静默 rc=1 → 判据假红。

这不是"块 7 没落地"：`arm64 无 M30 字面量拒绝` 已 PASS，且 chmod 后 stdout 与 GOLDEN 逐字节相同。
同类坑在 `tests/a64_mem_test.py::main` 有显式注释（"A64 产物必须是 AArch64 ELF：
`e_machine=183`、**可执行位**；否则 qemu 会…"）与 chmod 先例，本条是漏抄了那一步。

## 3. 修法

只动 `tests/f64_elf_test.py` 一处（+4 行：1 行 chmod + 3 行注释说明坑）：

```python
        if qemu:
            # qemu-aarch64 对**没有可执行位**的 ELF 会静默 rc=1（stdout/stderr 全空），
            # 看起来像 A64 运行时炸了；它其实根本没启动程序。qlmc 写产物默认 0644，
            # 所以跑之前必须 chmod（与 a64_mem_test.py 的同类判据一致）。
            os.chmod(out64, 0o755)
            rr = run([qemu, out64])
```

失败方向安全：判据不放松；chmod 只影响"能不能启动"，不改变任何断言口径。

## 4. 修后实测

```bash
cd /root/Quelmara/wt-f64elfix
python3 tests/f64_elf_test.py --qlmc /root/Quelmara/Quelmara/build/qlmc.exe
```

```text
  [PASS] --target elf 编译
  [PASS] --target win 编译
  [PASS] ELF 产物是 ELF64
  [PASS] PE 产物是 PE32+
  [PASS] --target elf 实跑 rc=0
  [PASS] --target win 实跑 rc=0
  [PASS] ELF/PE stdout 逐字节相同 —— 201B vs 201B
  [PASS] ELF/PE rc 相同 —— 0 vs 0
  [PASS] --target elf stdout == stage-0 golden
  [PASS] --target win stdout == stage-0 golden
  [PASS] stage-0 native stdout == GOLDEN —— rc=0
  [PASS] IR：17 个函数 RT_FPARSE 调用点 = 0
  [PASS] arm64 无 M30 字面量拒绝 —— 编译通过
  [PASS] arm64 qemu 实跑 stdout == GOLDEN —— rc=0

== 汇总：14 项通过 / 0 项失败 / 0 项跳过 ==   （exit 0）
```

关键数字：A64 实跑 **rc=1 → rc=0**，判据从假红转真绿；GOLDEN 与 ELF/PE/stage-0 三方仍逐字节相同（201B）。

## 5. 爆炸半径 / 门禁影响

- 改动只在**测试脚本**：不碰 `bootstrap/`、`std/`、`tests/*.qma`、`bench/`、`VERSION`、门禁脚本；
  不产生任何产物变化（`f64_elf.qma` 在 ELF/PE/A64 的产物与修前逐字节相同）。
- `tests/f64_elf_test.py` **当前未接进任何统一门禁**（`gate_all.py` 24 项、`run_a64_gates.sh`
  10 级、`ci.yml` 都未引用）——所以这条假红此前不会把门禁打红，但也意味着
  `std/f64` 的 A64 运行期判据一直没有自动保护。
- 同类扫描（按"文件里有没有 chmod"这一项静态比对，不是逐调用点证明）：`tests/` 下其余
  调用 qemu 的脚本都出现过 chmod（`a64_mem/f64/atomic/xchg/hello/frame_slot/fib/str2int/
  bss_align/auto_vec_dot/gfx/cse_zero_barrier`）；`at_abi_test.py` 走 `qemu -strace`，
  本机实测不依赖可执行位（15 项通过）。实测抽查：`a64_atomic` 29 通过、
  `a64_xchg` 32 通过/1 跳过、`a64_iface` 7 通过。
  **已知出现"qemu 静默 rc=1"假红的只有 `f64_elf_test.py` 一家**。

## 6. 建议（本分支不做，避免与在跑门禁/他人的 `run_a64_gates.sh` 写域冲突）

1. 把修好的 `tests/f64_elf_test.py` 接进 **`run_a64_gates.sh` 的下一级**（或 `gate_all` feat 层）：
   本机实测单跑约 3–5s（含 stage-0 复核与 17 函数 irdump），可接受；接入后这条
   "std/f64 在 A64 上跑不对就红"的判据才有门禁保护。
   **注意**：`run_a64_gates.sh` 正被 task-116（A64 网络）改第 11 级，建议等它合入后再接，避免同文件冲突。
2. `a64_atomic_test.py` / `a64_xchg_test.py` / `a64_iface_test.py` 也仍未接进 10 级门禁
   （`a64_exec` 级只做夹具执行级 stdout 差分，覆盖了行为但没覆盖这些脚本的专项判据）。
   三者本机实测合计 <15s，可在接入 `f64_elf_test` 的同一提交里一起接。
3. 不要用"qemu 返回码"直接当程序返回码：本次假红就是 qemu 自己的 rc=1。
   建议后续所有 A64 判据在 `rc != 0` 时同时检查 `stdout+stderr` 是否全空，
   并把"产物体积/可执行位"写进诊断，能一眼区分"qemu 没启动"与"程序错了"。

## 7. 复跑命令

```bash
cd /root/Quelmara/wt-f64elfix
python3 -m py_compile tests/f64_elf_test.py
python3 tests/f64_elf_test.py --qlmc /root/Quelmara/Quelmara/build/qlmc.exe   # 14/0/0, exit 0
git show --stat HEAD                                                          # 只此一处 +4 行
```
