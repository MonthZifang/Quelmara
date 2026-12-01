# v4.170 — 链式累加融合扩展到 `BINI` 形态（省掉每轮两次寄存器搬移）

- 日期：2026-12-02
- 任务：继续收口最差项。`b53_thread_sim`（2.38×）的热循环是
  `s = s + i * 2 + 1`，每轮有两条纯搬运。
- 影响面：编译器（`bootstrap/qlmc/qlmc.qma` 的 `_opt_chain_add`）。

## 症状

v4.157 的 `_opt_chain_add` 只认"**两条连续 ADD/SUB**"：

```
ADD t, v, x        ; t = v + x
ADD v, t, y        ; v = t + y
```

但 `s = s + i*2 + 1` 在 qlmc 里降级成**混合形态**（第二个加数是立即数，
所以走 `BINI` 而不是 `ADD`）：

```
BINI t, i, MUL, 2   ; t = i*2
ADD  r, s, t        ; r = s + t      ← 临时值 r
BINI s, r, ADD, 1   ; s = r + 1
```

发射出来每轮多两条搬移：

```
    mov  r8, r14        ; i
    shl  r8, 1          ; i*2
    mov  r9, r13        ; ← 白搬 s 到 r9
    add  r9, r8         ; r9 = s + i*2
    mov  r13, r9        ; ← 白搬回 s
    add  r13, 1
    add  r14, 1
```

`b53_thread_sim` 的 `work()` 循环 5 千万轮，这两条搬移是它 2.38× 里
最直接的一块。

## 改动

`_opt_chain_add` 增加第二段扫描：`ADD/SUB r, v, t` 紧跟
`BINI dst, r, OP_ADD/OP_SUB, imm`（`dst == v`）时，把第一条的 `dst` 直接
改成 `v`、第二条的基址也改成 `v`：

```
ADD  v, v, t        ; v = v + t
BINI v, v, ADD, 1   ; v = v + 1
```

判据（与第一段同源，全部形状级）：

- `r` 是临时值（`vpin == 0`）、**单定义、单使用**，使用者就是紧邻的那条 BINI；
- 第一条是 `ADD/SUB r, v, t`（`a == v`），且 `t != r`、`t != v`（杜绝别名自引用）；
- 第二条是 `BINI dst, r, OP_ADD/OP_SUB, imm`，且 `dst == v`（写回同一个变量）；
- `r`、`v` 都是 `TY_INT` 非聚合。

## 实测

`b53_thread_sim`，交替七轮：

| 版本 | 最小 |
|---|---|
| v4.169 | 10.76 ms |
| v4.170 | **8.44 ms** |

**−21.6%**（2.38× → 1.87×）。产物指令数 1539 → 1515，`work` 的热循环
从 10 条降到 **7 条**。

全表几何平均 **1.3302 → 1.3193**。同轮的其它变化经交替七轮复核均在噪声内：

| 基准 | 单轮表观 | 七轮 min 复核 |
|---|---|---|
| `b71_sum_squares` | +11.9% | **+1.3%**（噪声） |
| `b39_hash_open` | +9.8% | **−0.9%**（无回退） |
| `b4_array` | +6.6% | **−0.1%**（噪声） |
| `b44_stack_sim` | +4.4% | **+0.4%**（噪声） |
| `b46_strcat` | +2.9% | **−0.3%**（无回退） |

## 验证

| 项 | 结果 |
|---|---|
| 76 项基准输出校验和（vs v4.169） | **76/76 完全一致** |
| 自举不动点（stage-2 == stage-3） | **OK**（841216 B 逐字节相同） |
| `python tests/qlmc_test.py` | **PASS=138 FAIL=0** |
| `python tools/dev/qlmc_coverage.py` | **PASS：70 / 70** |
| check_docs / check_names / check_origin | 全 PASS |

## 一次虚惊（值得记）

第一次跑不动点时 `stage-3` **没能产出文件**，`cmp` 报"No such file"，
而 stage-2 只有 539136 B（正常应是 841216）。看起来像"改动破坏了自举"。

实际原因是我把 `-o /tmp/r8s2.exe` 和 `-o /tmp/r8s3.exe` 写在了同一条
`&&` 链里，前一步的 qlmc 输出被后续 `grep` 管道截断（`tail -1` 之外的
错误信息全丢了），而 `/tmp/r8s2.exe` 是**上一次实验留下的残缺文件**。

**教训**：跑不动点前先 `rm -f` 两个产物文件，并且**单独看每一步的退出码
与文件大小** —— 不能只依赖 `&&` 链的"没报错"。用
`ls -la` 确认 stage-2 与 stage-3 都存在且字节数相等，再 `cmp`。
