# v4.223 — `--tune` 自动调参 + ISA 中性 ≤1.5× 门禁

- 日期：2026-12-07
- 任务：把「自动调控」与「CI 防止标准退化」接上。
- 影响面：`bench/speed/run.py`、`tools/dev/isa_gate.py`（新）、
  `.github/workflows/bench.yml`、`docs/05-toolchain.md`。编译器零改动。

## ① `run.py --tune`：逐基准自动扫 loop_align

```bash
python3 bench/speed/run.py --tune --only b49_floyd --tune-aligns 8,16 --reps 5
python3 bench/speed/run.py --tune --only b49_floyd --tune-aligns 8,16 --tune-write
```

- 对每个候选 `loop_align` 用子进程重新走**完整链路**（构建 + 跨语言校验和 +
  min-of-N），取最小耗时；不是只换编译参数测一次。
- 默认只扫**已有 `[bench.<id>]` 覆盖**的基准（当前 3 条），
  `--only` 指定别的，`--tune-all` 才扫全部 76 项（数小时）。
- `--tune-write` 写回 `Quelmara.toml` 的同名段：只更新/插入
  `loop_align = N`，保留注释和其它键，不重排文件。
- 推荐值同时以 TOML 片段打印，不写文件也能人工抄。

实测（本机）：`b22_knapsack` 在 align 0 / 16 下分别 0.772 / 0.756 ms，
工具正确识别 16 更优并给出可写回片段（是否采纳由人决定，避免把噪声写进配置）。

## ② `tools/dev/isa_gate.py`：把「非硬件项 ≤1.5×」变成门禁

流程：

1. 读 `run.py` 的结果 JSON（CI 里是 `bench.json`）；
2. 取出所有 `quelmara / C > 1.5` 的项；
3. **只对这些项**跑 `tools/dev/isa_neutral_compare.py`（省时间）；
4. 判定：
   - `已追平` / `ISA 限制` → 放过（C 侧 AVX2 自动向量化，qlmc 是标量编译器）；
   - qlmc 绝对耗时 < 20 µs → 记为**计时下限**放过（裸 syscall `now_ns()`
     一对约 651 ns，计时区只有一两微秒时比的是时钟开销）；
   - 标量 C 仍 >1.5× → FAIL；
5. 噪声带：工具口径是 `qlmc/标量C ≤ 1.10` 判 ISA；门禁额外允许到
   **1.20**（项目文档记录本机抖动可达 ±40%），并在输出里注明。

本机实测：4 项 >1.5×，判定为
`b75` 计时下限、`b61/b52/b48` ISA 限制（qlmc/标量 C = 1.04/0.98/0.99），
**PASS**。

## ③ CI 接入（分阶段）

`bench.yml` 的 ubuntu 作业在语言基准之后新增一步：

```yaml
python tools/dev/isa_gate.py --bench-json bench.json --reps 5 --warn-only
```

**首次接入用 `--warn-only`**：先把分类结果打进 job summary 和 artifact
（`isa.md`），观察一轮 CI runner 上的稳定性；确认后删掉 `--warn-only`
即成为会红的硬门禁。这样不会在还不知道 CI 机器分类是否与本地一致时
先把主干打红 —— 但门禁工具本身默认是严格的（本地/手动跑会返回 1）。

## 验证

| 项 | 结果 |
|---|---|
| `python3 -c "import yaml; ..."` | `bench.yml` 解析通过，posix 步骤含新门禁 |
| `python3 bench/speed/run.py --tune --only b22_knapsack ...` | 正确测出两档并推荐更优值 |
| `_update_toml_bench` 临时文件测试 | 更新已有键 / 追加新段均正确，注释保留 |
| `isa_gate.py --bench-json build/speed/results.json` | 本机 4 项全部归因，PASS |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
