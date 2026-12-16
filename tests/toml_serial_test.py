#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一核心 G5：qlmc 读项目根 Quelmara.toml 的 `[core]` 单核配置（ELF + strace）。

判据（与 docs/reports/TOML-SERIAL-REPORT.md 同口径）：

  1) 同一份显式 parfor 夹具，在**没有** Quelmara.toml 的目录里编出来的 ELF
     必须真的起线程（strace `-e clone,clone3` 数到 clone > 0）；
  2) 在 `[core] multicore = false` 或 `threads = 1` 的目录里编出来 →
     **0 clone**，且产物与同目录 `--serial` 编出来的**逐字节相同**
     （配置必须等价于 CLI 开关，不是"另一条近似路径"）；
  3) 所有产物的 stdout 逐字节相同（统一核心 P1：单核语义不变）；
  4) 非法值（multicore = "x" / threads = -1 / threads = "1" / 重复键）→
     rc=2 + stderr 点名 `Quelmara.toml:<行>` 与键名，且**不产出**文件；
  5) 不相关的段/键、注释、缺失文件、`multicore = true` → 行为与今天一致
     （仍并行，产物与无配置逐字节相同）；
  6) 仓库根的真实 Quelmara.toml（多段多键）能被容忍：默认配置 → 仍并行；
     把它改成 multicore = false → 0 clone 且产物 == `--serial`。

用法：

    python3 tests/toml_serial_test.py --qlmc build/qlmc.exe
    python3 tests/toml_serial_test.py --qlmc /tmp/toml/qlmc_new

退出码：0 = 全 PASS；1 = 有 FAIL；2 = 环境不满足（缺 strace / 编译器）。
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "unified_core" / "explicit.qma"
REAL_CFG = ROOT / "Quelmara.toml"

# explicit.qma：acc=7，parfor i in 0..2_000_000 { acc += i * i }
N = 2_000_000
EXPECTED = f"{7 + (N - 1) * N * (2 * N - 1) // 6}\n"

ENV = {**os.environ, "WINEDEBUG": "-all"}
CLONE_RE = re.compile(r"^(?:clone|clone3)\(")


def run(cmd, cwd, timeout=180):
    return subprocess.run([str(c) for c in cmd], cwd=str(cwd),
                          capture_output=True, timeout=timeout, env=ENV)


def compiler_cmd(qlmc: Path):
    """qlmc 路径 → 调用命令；PE 产物（MZ）走 wine。"""
    qlmc = qlmc.resolve()
    if not qlmc.is_file():
        print(f"[setup] 编译器不存在：{qlmc}")
        raise SystemExit(2)
    cmd = [qlmc]
    with qlmc.open("rb") as f:
        if f.read(2) == b"MZ":
            wine = shutil.which("wine")
            if not wine:
                print("[setup] 这是 PE 编译器，但本机没有 wine")
                raise SystemExit(2)
            cmd.insert(0, wine)
    return [str(x) for x in cmd]


def count_clones(exe: Path):
    """跑 ELF 产物并数 clone/clone3；返回 (stdout 字节, clone 数)。"""
    exe.chmod(0o755)
    trace = exe.with_suffix(exe.suffix + ".trace")
    r = run(["strace", "-e", "trace=clone,clone3", "-o", trace, exe],
            cwd=exe.parent)
    if r.returncode != 0:
        raise RuntimeError(f"产物 rc={r.returncode}: "
                           f"{r.stderr.decode('utf-8', 'replace')[:400]}")
    lines = trace.read_text(errors="replace").splitlines()
    return r.stdout, sum(1 for line in lines if CLONE_RE.match(line))


class Ctx:
    def __init__(self, compiler):
        self.compiler = compiler
        self.ok = 0
        self.fail = 0

    def check(self, cond, label, detail=""):
        if cond:
            self.ok += 1
            print(f"PASS {label} {detail}".rstrip(), flush=True)
        else:
            self.fail += 1
            print(f"FAIL {label} {detail}".rstrip(), flush=True)
        return bool(cond)

    def build(self, proj: Path, out: str, extra=()):
        """在 proj（cwd）里用 fixture 编 ELF；返回 (CompletedProcess, 产物路径)。"""
        out_path = proj / out
        if out_path.exists():
            out_path.unlink()
        r = run([*self.compiler, "build", "explicit.qma", "--target", "elf",
                 "-o", out, *extra], cwd=proj)
        return r, out_path

    def build_ok(self, proj: Path, tag: str, extra=()):
        r, out = self.build(proj, tag + ".elf", extra)
        self.check(r.returncode == 0 and out.is_file(),
                   f"{tag}：编译 rc=0", "")
        if r.returncode != 0 or not out.is_file():
            print(r.stdout.decode("utf-8", "replace")[-400:], flush=True)
            print(r.stderr.decode("utf-8", "replace")[-400:], flush=True)
        return out

    def run_product(self, exe: Path, label: str):
        try:
            stdout, clones = count_clones(exe)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self.check(False, f"{label}：产物可运行", repr(exc))
            return b"", None
        self.check(stdout == EXPECTED.encode(), f"{label}：stdout 逐字节正确",
                   f"got={stdout[:40]!r}")
        return stdout, clones


def invalid_cases():
    """(标签, 配置文本, stderr 里必须出现的片段)。行号固定是 2。"""
    return [
        ("multicore 字符串", '[core]\nmulticore = "x"\n',
         ("Quelmara.toml:2", "multicore", "需要 true 或 false")),
        ("multicore 大写", "[core]\nmulticore = False\n",
         ("Quelmara.toml:2", "multicore", "需要 true 或 false")),
        ("threads 负数", "[core]\nthreads = -1\n",
         ("Quelmara.toml:2", "threads", "0..4096")),
        ("threads 字符串", '[core]\nthreads = "1"\n',
         ("Quelmara.toml:2", "threads", "0..4096")),
        ("threads 浮点", "[core]\nthreads = 1.0\n",
         ("Quelmara.toml:2", "threads", "0..4096")),
        # 2^64+1：若整数解析回绕会变成 1（= 单核），必须按越界报错而不是接受。
        ("threads 超长数字", "[core]\nthreads = 18446744073709551617\n",
         ("Quelmara.toml:2", "threads", "0..4096")),
        ("threads 空值", "[core]\nthreads =\n",
         ("Quelmara.toml:2", "threads", "0..4096")),
        ("multicore 重复", "[core]\nmulticore = false\nmulticore = true\n",
         ("Quelmara.toml:3", "multicore", "重复定义")),
    ]


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--qlmc", type=Path, default=Path("build/qlmc.exe"),
                    help="被测 qlmc（PE 自动走 wine）；默认 build/qlmc.exe")
    args = ap.parse_args()

    if shutil.which("strace") is None:
        print("[setup] 本机没有 strace：clone 证据是判据的一部分，明确失败。")
        return 2
    if not FIXTURE.is_file():
        print(f"[setup] 缺少夹具 {FIXTURE}")
        return 2

    ctx = Ctx(compiler_cmd(args.qlmc))
    print(f"[setup] qlmc = {args.qlmc.resolve()}")

    with tempfile.TemporaryDirectory(prefix="qlmc-toml-serial-") as td:
        proj = Path(td)
        shutil.copyfile(FIXTURE, proj / "explicit.qma")
        cfg = proj / "Quelmara.toml"

        # ---- 基准：没有配置 → 必须并行 ----
        default = ctx.build_ok(proj, "default")
        _, d_clones = ctx.run_product(default, "无配置")
        ctx.check(d_clones is not None and d_clones > 0,
                  "无配置：真的起线程（clone > 0）", f"clones={d_clones}")
        default_bytes = default.read_bytes() if default.is_file() else b""

        # ---- CLI --serial → 0 clone，作为配置的逐字节对照 ----
        serial = ctx.build_ok(proj, "serial", ("--serial",))
        _, s_clones = ctx.run_product(serial, "--serial")
        ctx.check(s_clones == 0, "--serial：0 clone", f"clones={s_clones}")
        serial_bytes = serial.read_bytes() if serial.is_file() else b""

        # ---- [core] multicore = false → == --serial ----
        cfg.write_text("[core]\nmulticore = false\nthreads = 0\n",
                       encoding="utf-8")
        mc = ctx.build_ok(proj, "cfg_multicore")
        _, m_clones = ctx.run_product(mc, "multicore=false")
        ctx.check(m_clones == 0, "multicore=false：0 clone", f"clones={m_clones}")
        ctx.check(mc.is_file() and mc.read_bytes() == serial_bytes,
                  "multicore=false：产物 == --serial（逐字节）")

        # ---- [core] threads = 1 → == --serial ----
        cfg.write_text("[core]\nthreads = 1\n", encoding="utf-8")
        th = ctx.build_ok(proj, "cfg_threads1")
        _, t_clones = ctx.run_product(th, "threads=1")
        ctx.check(t_clones == 0, "threads=1：0 clone", f"clones={t_clones}")
        ctx.check(th.is_file() and th.read_bytes() == serial_bytes,
                  "threads=1：产物 == --serial（逐字节）")

        # ---- threads=1 带行尾注释 / [ core ] 带空白 ----
        cfg.write_text("# 顶层注释\n[ core ]\nthreads = 1  # 单核\n\n"
                       "[build]\nbounds_check = false\n", encoding="utf-8")
        th2 = ctx.build_ok(proj, "cfg_threads1_comment")
        _, t2_clones = ctx.run_product(th2, "threads=1+注释")
        ctx.check(t2_clones == 0, "threads=1+注释：0 clone", f"clones={t2_clones}")
        ctx.check(th2.is_file() and th2.read_bytes() == serial_bytes,
                  "threads=1+注释：产物 == --serial（逐字节）")

        # ---- multicore=true + 无关段/键 → 仍并行，产物 == 无配置 ----
        cfg.write_text(
            "# 默认多核\n[core]\nmulticore = true\nthreads = 0\n"
            "affinity = \"none\"\npreempt = true\n\n"
            "[net]\nmulticore = false\nbackend = \"auto\"\n\n"
            "[memory]\narena_default = false\n", encoding="utf-8")
        neutral = ctx.build_ok(proj, "cfg_neutral")
        _, n_clones = ctx.run_product(neutral, "无关段/键")
        ctx.check(n_clones is not None and n_clones > 0,
                  "无关段/键：仍并行（clone > 0）", f"clones={n_clones}")
        ctx.check(neutral.is_file() and neutral.read_bytes() == default_bytes,
                  "无关段/键：产物 == 无配置（逐字节）")

        # ---- 配置不能把 CLI --serial 关掉 ----
        cli = ctx.build_ok(proj, "cfg_neutral_serial", ("--serial",))
        _, c_clones = ctx.run_product(cli, "配置+--serial")
        ctx.check(c_clones == 0, "配置+--serial：CLI 优先，0 clone",
                  f"clones={c_clones}")
        ctx.check(cli.is_file() and cli.read_bytes() == serial_bytes,
                  "配置+--serial：产物 == --serial（逐字节）")

        # ---- 非法值 → rc=2 + 点名 + 不产出 ----
        for i, (label, text, wants) in enumerate(invalid_cases()):
            cfg.write_text(text, encoding="utf-8")
            r, out = ctx.build(proj, f"bad_{i}.elf")
            stderr = r.stderr.decode("utf-8", "replace").strip()
            ctx.check(r.returncode == 2, f"{label}：rc=2", f"rc={r.returncode}")
            missing = [w for w in wants if w not in stderr]
            ctx.check(not missing, f"{label}：stderr 点名",
                      f"missing={missing} stderr={stderr[:160]!r}")
            ctx.check(not out.exists(), f"{label}：不产出文件")

        # ---- 配置读取失败（路径是目录）→ 明确诊断 ----
        cfg.unlink()
        cfg.mkdir()
        r, out = ctx.build(proj, "bad_dir.elf")
        stderr = r.stderr.decode("utf-8", "replace").strip()
        ctx.check(r.returncode == 2, "配置不可读：rc=2", f"rc={r.returncode}")
        ctx.check("Quelmara.toml" in stderr and "打不开" in stderr,
                  "配置不可读：stderr 点名", f"stderr={stderr[:160]!r}")
        cfg.rmdir()

        # ---- 配置文件不存在 → 与基准逐字节相同 ----
        absent = ctx.build_ok(proj, "absent")
        _, a_clones = ctx.run_product(absent, "文件不存在")
        ctx.check(a_clones is not None and a_clones > 0,
                  "文件不存在：仍并行（clone > 0）", f"clones={a_clones}")
        ctx.check(absent.is_file() and absent.read_bytes() == default_bytes,
                  "文件不存在：产物 == 无配置（逐字节）")

        # ---- 仓库根的真实配置：多段多键可容忍；改一行即单核 ----
        if REAL_CFG.is_file():
            real = REAL_CFG.read_text(encoding="utf-8")
            if "[core]" in real and re.search(r"(?m)^\s*multicore\s*=", real):
                cfg.write_text(real, encoding="utf-8")
                real_def = ctx.build_ok(proj, "real_cfg")
                _, rd_clones = ctx.run_product(real_def, "真实配置(默认)")
                ctx.check(rd_clones is not None and rd_clones > 0,
                          "真实配置(默认)：仍并行（clone > 0）",
                          f"clones={rd_clones}")
                ctx.check(real_def.is_file() and
                          real_def.read_bytes() == default_bytes,
                          "真实配置(默认)：产物 == 无配置（逐字节）")
                single = re.sub(r"(?m)^\s*multicore\s*=\s*true.*$",
                                "multicore = false", real, count=1)
                cfg.write_text(single, encoding="utf-8")
                real_s = ctx.build_ok(proj, "real_cfg_single")
                _, rs_clones = ctx.run_product(real_s, "真实配置(单核)")
                ctx.check(rs_clones == 0,
                          "真实配置(单核)：0 clone", f"clones={rs_clones}")
                ctx.check(real_s.is_file() and
                          real_s.read_bytes() == serial_bytes,
                          "真实配置(单核)：产物 == --serial（逐字节）")
            else:
                print("SKIP 真实配置：仓库根 Quelmara.toml 没有可改的 [core] "
                      "multicore 行")
        else:
            print("SKIP 真实配置：仓库根没有 Quelmara.toml")

    total = ctx.ok + ctx.fail
    print(f"\n{ctx.ok}/{total} PASS，{ctx.fail} FAIL")
    return 1 if ctx.fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
