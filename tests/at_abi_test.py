#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""at_abi_test —— aarch64 `*at` 系列 syscall ABI 门禁

## 为什么需要这条门禁

aarch64 **没有** `mkdir(2)` / `unlink(2)` / `access(2)` 独立入口，只有
`mkdirat(34)` / `unlinkat(35)` / `faccessat(48)`，第一个参数是 `dirfd`
（相对 cwd 传 `AT_FDCWD = -100`）。`SYSCALLS["aarch64"]` 的号一直是对的，
但发射层照抄了 x86-64 的 2/2/3 参数顺序，于是：

    mkdirat(路径指针, 0755, 0)          → -EFAULT
    unlinkat(路径指针, 0, 0)            → -EFAULT
    faccessat(路径指针, F_OK, 0, ...)   → -EFAULT

失败是**静默的负数返回**（`fs_mkdir` 的幂等分支只看 0/-EEXIST，
-EFAULT 照样走"失败"），程序不崩、目录没建出来 —— 没有门禁就发现不了。

## 三层证据（qemu 缺失时第 2/3 层显式 SKIP）

1. **静态 IR**：`syscall` 指令的 args 列表就是 AArch64 的 x0..x5
   （`tools/stage0/qlm_arm64.py` 的 `gen_instr("syscall")`：
   `[(src_move(a), ("r", ARG_REGS[i])) for i, a in enumerate(args)]`，
   `ARG_REGS = [X0..X7]`）。断言 aarch64 的 34/35/48 第一个实参是
   `("imm", -100)`、第二个是路径 vreg；x86-64 的 83/87/21 反过来。
   同时钉住 ppoll(73) 的 5 参数形状，以及 aarch64 表里**没有** poll(7)。
2. **运行期（qemu-aarch64 -strace）**：跑一个同时用 `fs_mkdir` /
   `fs_remove` / `file_exists` 的程序，断言 strace 里是
   `mkdirat(AT_FDCWD,"...",0755)` / `unlinkat(AT_FDCWD,"...",0)` /
   `faccessat(AT_FDCWD,"...",F_OK,0)`，且程序输出/文件系统效果全对。
3. **ppoll 运行期**：`tcp_send_n_to` 的等待在 aarch64 上走
   `ppoll(73)`（timeout 是 `struct timespec` 指针，5 参数）。起一个
   本地 TCP 服务端，断言 `qemu -strace` 里出现 `ppoll(...,1,...)` 且
   数据真的送达 —— 修前这里在运行库合成阶段直接 `KeyError: 'poll'`。

用法：`python3 tests/at_abi_test.py`（在仓库根目录跑；无 qemu 时自动
只跑静态层并打印 SKIP 原因，不会假绿）。
"""

import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "stage0"))

import qlm_native as N          # noqa: E402
import qlm_arm64 as A           # noqa: E402

GATEDIR = os.path.join(ROOT, "build", "at_abi_gate")
FAIL = 0
SKIP = 0


def check(cond, label):
    global FAIL
    if cond:
        print(f"  ✅ {label}")
    else:
        FAIL += 1
        print(f"  ❌ {label}")


def skip(label):
    global SKIP
    SKIP += 1
    print(f"  ⏭️  SKIP {label}")


def syscalls(fns, nums):
    """按调用号收集 (函数名, 实参列表)；实参列表下标 == x0..x5。"""
    found = {}
    for f in fns:
        for ins in f.instrs:
            if ins[0] == "syscall" and ins[2] in nums:
                found.setdefault(ins[2], []).append((f.name, ins[3]))
    return found


def lower(src, arch):
    fns, _low, _cfg = N.lower_and_optimize(src, arch=arch, optimize=True)
    return fns


def write_probe(name, text):
    path = os.path.join(GATEDIR, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


FS_PROBE = """\
// at_abi_test 生成：fs_mkdir / fs_remove / file_exists 的 *at ABI 探针
module at_abi_probe

fn main() {
    let d = "build/at_abi_gate/dir"
    let f = "build/at_abi_gate/file.txt"
    fs_remove(f)
    print(fs_mkdir(d))
    print(fs_mkdir(d))
    print(file_exists(d))
    print(write_text(f, "hello"))
    print(file_exists(f))
    print(file_exists("build/at_abi_gate/missing_zzz"))
    print(fs_remove(f))
    print(fs_remove(f))
    print(file_exists(f))
}
"""

TCP_PROBE = """\
// at_abi_test 生成：tcp_send_n_to → aarch64 必须走 ppoll(73)
module at_abi_tcp

fn main() {
    let fd = tcp_connect("127.0.0.1", __PORT__)
    if fd < 0 {
        print(-1)
        return
    }
    let s = "hello"
    let p = str_ptr(s)
    print(tcp_send_n_to(fd, p, 5, 1000))
    print(tcp_recv(fd, 16))
    tcp_close(fd)
}
"""


# ---------------------------------------------------------------------------
# 1) 静态 IR：args 列表 == 参数寄存器顺序
# ---------------------------------------------------------------------------
def static_checks(fs_src, tcp_src):
    print("[1] 静态 IR：syscall 实参顺序（args[i] → x{i}）")
    check(A.ARG_REGS[:6] == [A.X0, A.X1, A.X2, A.X3, A.X4, A.X5],
          "A64 发射器契约：args[0..5] 依次装 x0..x5")

    # ---- 表值 ----
    tab = N.SYSCALLS["aarch64"]
    check(tab.get("mkdirat") == 34, "表：aarch64 mkdirat = 34")
    check(tab.get("unlinkat") == 35, "表：aarch64 unlinkat = 35")
    check(tab.get("faccessat") == 48, "表：aarch64 faccessat = 48")
    check(tab.get("ppoll") == 73, "表：aarch64 ppoll = 73")
    check("poll" not in tab, "表：aarch64 没有 poll(7)（不静默用错号）")
    check("epoll_wait" not in tab,
          "表：aarch64 不填 epoll_wait（22 是 6 参数 epoll_pwait；阶段 0 无发射点）")
    check(N.AT_FDCWD == -100, "常量：AT_FDCWD = -100")

    # ---- fs 探针：aarch64 ----
    a64 = syscalls(lower(fs_src, "aarch64"), {34, 35, 48})
    check(34 in a64, "aarch64 产物里有 mkdirat(34)")
    for fn, args in a64.get(34, []):
        check(args[0] == ("imm", -100), f"mkdirat x0 = AT_FDCWD（{fn}）")
        check(isinstance(args[1], int), f"mkdirat x1 = 路径 vreg（{fn}）")
        check(args[2] == ("imm", 0o755), f"mkdirat x2 = 0755（{fn}）")
    check(35 in a64, "aarch64 产物里有 unlinkat(35)")
    for fn, args in a64.get(35, []):
        check(args[0] == ("imm", -100), f"unlinkat x0 = AT_FDCWD（{fn}）")
        check(isinstance(args[1], int), f"unlinkat x1 = 路径 vreg（{fn}）")
        check(args[2] == ("imm", 0), f"unlinkat x2 = flags 0（{fn}）")
    check(48 in a64, "aarch64 产物里有 faccessat(48)")
    for fn, args in a64.get(48, []):
        check(args[0] == ("imm", -100), f"faccessat x0 = AT_FDCWD（{fn}）")
        check(isinstance(args[1], int), f"faccessat x1 = 路径 vreg（{fn}）")
        check(args[2] == ("imm", 0), f"faccessat x2 = F_OK 0（{fn}）")
        check(args[3] == ("imm", 0), f"faccessat x3 = flags 0（{fn}）")

    # ---- fs 探针：x86-64 必须保持 2/2/3 参数（反向断言，防止改错边）----
    x86 = syscalls(lower(fs_src, "x86_64"), {21, 83, 87})
    check(83 in x86, "x86-64 产物里有 mkdir(83)")
    for fn, args in x86.get(83, []):
        check(args[0] != ("imm", -100), f"mkdir x0 是路径、不是 -100（{fn}）")
        check(args[1] == ("imm", 0o755), f"mkdir x1 = 0755（{fn}）")
    check(87 in x86, "x86-64 产物里有 unlink(87)")
    for fn, args in x86.get(87, []):
        check(args[0] != ("imm", -100), f"unlink x0 是路径、不是 -100（{fn}）")
        check(args[1] == ("imm", 0), f"unlink x1 = 0（{fn}）")
    check(21 in x86, "x86-64 产物里有 access(21)")
    for fn, args in x86.get(21, []):
        check(args[0] != ("imm", -100), f"access x0 是路径、不是 -100（{fn}）")
        check(args[1] == ("imm", 0), f"access x1 = F_OK 0（{fn}）")

    # ---- ppoll：aarch64 5 参数 / x86-64 仍是 poll 3 参数 ----
    ta64 = syscalls(lower(tcp_src, "aarch64"), {7, 73})
    check(73 in ta64, "aarch64 的 tcp_send_n_to 等待走 ppoll(73)")
    check(7 not in ta64, "aarch64 的 tcp_send_n_to 不发 poll(7)")
    for fn, args in ta64.get(73, []):
        check(len(args) == 5, f"ppoll 5 参数（{fn}）")
        check(args[1] == ("imm", 1), f"ppoll x1 = nfds 1（{fn}）")
        check(args[3] == ("imm", 0) and args[4] == ("imm", 0),
              f"ppoll x3/x4 = sigmask/sigsetsize 0（{fn}）")
    tx86 = syscalls(lower(tcp_src, "x86_64"), {7, 73})
    check(7 in tx86, "x86-64 的 tcp_send_n_to 仍走 poll(7)")
    check(73 not in tx86, "x86-64 不发 ppoll(73)")
    for fn, args in tx86.get(7, []):
        check(len(args) == 3, f"poll 3 参数（{fn}）")


# ---------------------------------------------------------------------------
# 2) 运行期：qemu-aarch64 -strace 看真实参数
# ---------------------------------------------------------------------------
def build(src, out):
    cmd = [sys.executable, os.path.join(ROOT, "tools", "stage0", "qlm_cli.py"),
           "build", src, "--target", "arm64", "-o", out, "--no-cache"]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=300)
    return r.returncode == 0, (r.stdout + r.stderr)


def run_qemu(binary, timeout=120):
    return subprocess.run(["qemu-aarch64", "-strace", binary], cwd=ROOT,
                          capture_output=True, text=True, timeout=timeout)


def runtime_fs():
    print("[2] 运行期：qemu-aarch64 -strace 的 *at 参数")
    if shutil.which("qemu-aarch64") is None:
        skip("qemu-aarch64 不存在 —— 只做了静态 IR 核对")
        return
    shutil.rmtree(GATEDIR, ignore_errors=True)
    os.makedirs(GATEDIR, exist_ok=True)
    fs_src = write_probe("fs_probe.qma", FS_PROBE)
    out = os.path.join(GATEDIR, "fs_probe")
    ok, log = build(fs_src, out)
    check(ok, "aarch64 fs 探针编译通过")
    if not ok:
        print(log)
        return
    r = run_qemu(os.path.relpath(out, ROOT))
    check(r.returncode == 0, f"fs 探针退出码 0（实际 {r.returncode}）")
    want = ["0", "0", "1", "5", "1", "0", "0", "-1", "0"]
    check(r.stdout.splitlines() == want,
          f"fs 语义输出 {want}（实际 {r.stdout.splitlines()}）")
    tr = r.stderr
    # 三个调用都必须以 dirfd 开头；qemu 把 -100 打印成 AT_FDCWD
    at_lines = [l for l in tr.splitlines()
                if re.search(r"\b(mkdirat|unlinkat|faccessat)\(", l)]
    check(at_lines and all(re.search(r"\((?:AT_FDCWD|-100),", l)
                           for l in at_lines),
          "所有 *at 调用的 x0 都是 AT_FDCWD(-100)")
    check(re.search(r'mkdirat\(AT_FDCWD,"[^"]+",0?755\) = 0', tr) is not None,
          'mkdirat(AT_FDCWD,"...",0755) = 0')
    check(re.search(r'mkdirat\(AT_FDCWD,"[^"]+",0?755\) = -1 errno=17', tr) is not None,
          "mkdirat 第二次 = -1 EEXIST（幂等分支）")
    check(re.search(r'unlinkat\(AT_FDCWD,"[^"]+",0\) = 0', tr) is not None,
          'unlinkat(AT_FDCWD,"...",0) = 0')
    check(re.search(r'unlinkat\(AT_FDCWD,"[^"]+",0\) = -1 errno=2', tr) is not None,
          "unlinkat 第二次 = -1 ENOENT")
    check(re.search(r'faccessat\(AT_FDCWD,"[^"]+",F_OK,0\) = 0', tr) is not None,
          'faccessat(AT_FDCWD,"...",F_OK,0) = 0')
    check(re.search(r'faccessat\(AT_FDCWD,"[^"]+",F_OK,0\) = -1 errno=2', tr) is not None,
          "faccessat 不存在的路径 = -1 ENOENT")
    # 真实副作用：目录建出来、文件删掉了
    check(os.path.isdir(os.path.join(GATEDIR, "dir")), "目录真的建出来了")
    check(not os.path.exists(os.path.join(GATEDIR, "file.txt")), "文件真的删掉了")
    shutil.rmtree(os.path.join(ROOT, "build", "at_abi_gate"), ignore_errors=True)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def runtime_ppoll(tcp_template):
    print("[3] 运行期：ppoll(73) 的 5 参数 + 数据真的送达")
    if shutil.which("qemu-aarch64") is None:
        skip("qemu-aarch64 不存在 —— 只做了静态 IR 核对")
        return
    os.makedirs(GATEDIR, exist_ok=True)
    port = free_port()
    src = write_probe("tcp_probe.qma", tcp_template.replace("__PORT__", str(port)))
    out = os.path.join(GATEDIR, "tcp_probe")
    ok, log = build(src, out)
    check(ok, "aarch64 tcp_send_n_to 探针编译通过（修前 KeyError: 'poll'）")
    if not ok:
        print(log)
        return

    got = []
    ready = threading.Event()

    def server():
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(1)
        ready.set()
        conn, _ = srv.accept()
        data = conn.recv(16)
        got.append(data)
        conn.sendall(data)
        time.sleep(0.2)
        conn.close()
        srv.close()

    t = threading.Thread(target=server, daemon=True)
    t.start()
    ready.wait(5)
    r = run_qemu(os.path.relpath(out, ROOT))
    t.join(10)
    check(r.returncode == 0, f"tcp 探针退出码 0（实际 {r.returncode}）")
    check(r.stdout.splitlines() == ["5", "hello"],
          f"tcp 输出 ['5','hello']（实际 {r.stdout.splitlines()}）")
    check(got == [b"hello"], f"服务端真的收到 hello（实际 {got}）")
    check(re.search(r"ppoll\(0x[0-9a-f]+,1,0x[0-9a-f]+,\(nil\)\) = 1", r.stderr)
          is not None,
          "strace: ppoll(fds,1,timespec,NULL) = 1")
    check(re.search(r"(?<!p)poll\(", r.stderr) is None,
          "strace: 没有非 ppoll 的 poll(7) 调用")
    shutil.rmtree(os.path.join(ROOT, "build", "at_abi_gate"), ignore_errors=True)


def main():
    os.makedirs(GATEDIR, exist_ok=True)
    fs_src = write_probe("fs_probe.qma", FS_PROBE)
    # 静态层用固定端口即可（不实际连接）
    tcp_src = write_probe("tcp_static.qma", TCP_PROBE.replace("__PORT__", "19997"))
    static_checks(fs_src, tcp_src)
    runtime_fs()
    runtime_ppoll(TCP_PROBE)
    print("----------------------------------------")
    print(f"FAIL={FAIL} SKIP={SKIP}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
