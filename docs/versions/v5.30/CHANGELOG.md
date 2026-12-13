# v5.30 — A64 ELF 容器：**aarch64 版 PIE 容器落地**（ET_DYN + p_align 0x4000）

- 日期：2026-12-14

## 一、结果

| | x86-64（63 轨） | **aarch64（183 轨）** |
|---|---|---|
| `e_machine` | 62 | **183** |
| `e_type` | `ET_EXEC` | **`ET_DYN`（PIE）** |
| `p_align` | 0x1000 | **0x4000（16 KB 页）** |
| 入口/基址/布局 | 0x400078 / 0x400000 / 单 PT_LOAD | **同** |

**x86-64 一侧逐字节不动**，aarch64 一侧按 Android 要求全部到位。

## 二、容器自检（120 B 空 ELF）

`qlmc a64-elf-selftest` 直接写一个只有 `ehdr` + `phdr` 的空容器（无代码），`readelf` 实测：

```
Type:    DYN (Shared object file)
Machine: AArch64        ← e_machine = 183
```

```
readelf -l: 单 LOAD, vaddr 0x400000, filesz/memsz 0x78, Align 0x4000   ← 16 KB
```

`entry=0x400078`、`phoff=64`、1 phdr、0 sections。

**sha256 `c0a3641c…`。**

## 三、x86 产物：**215 组逐字节相同，0 差异**

`product_ab.py`，115 fixtures × {pe, elf} = 230 组：

| | 逐字节相同 | 两侧同拒 | 差异 |
|---|---:|---:|---:|
| PE | 109 | 6 | **0** |
| ELF | 106 | 9 | **0** |

**两个冷编均 stage-0 `--target win`**：base 399.5 s / new 398.1 s。

## 四、`--target arm64` 仍 **rc=2 + 无产物**

第二道闸从 `build_elf` 挪到 main 的 build 路径（blob 分配前）。
有函数源：`_emit_fn_a64` stub 的 4 行诊断。`a64_arch_test` **7/7 PASS**。

## 五、🔴 agent 纠正了我给的帧数

> 我给它的："帧必须不变（`_emit_ir` 296 / `_lower_builtin` 63）"

**实测 HEAD 基线是 `_emit_ir` 298 / `_lower_builtin` 65。**

证据链：
| 编译器 | 源 | `_emit_ir` | `_lower_builtin` |
|---|---|---:|---:|
| HEAD 编译器 | HEAD 源 | **298** | **65** |
| 同编译器 | **v5.26 源** | 296 | 63 |
| A64-C 编译器 | HEAD 源 | 298 | 65 |
| A64-C 编译器 | A64-C 源 | 298 | 65 |

⇒ **A64-C 没改帧**；296/63 是 v5.26 的旧数，**v5.27 的返回类型检查涨了 2 槽**。

> **它没有盲信我给的数字，而是自己量了基准。** 这正是 R4 要求的纪律。

## 六、它诊断出的另一件事实（如实报告）

**base `967ec0b` 上 `qlmc_test` 是 `PASS=401 FAIL=1`**，唯一 FAIL 是 `tail_ret0`，
且发生在 **stage-0 侧**（v5.27 新检查 + `CASES` 未同步）。

**upstream `711a449`（v5.29）已把它从 `CASES` 移除** —— 所以不是 A64-C 的回归，它也没改这个无关测试。

**（v5.29 已修，见上一版 CHANGELOG"修掉 master 上一个隐藏红"。）**

## 七、它还发现一处文档与代码不符

`A64-0` handoff 说"no-fn 源由 `build_elf` 闸拦下"，
**实际是 `len(fns) < 1`（"源文件里没有函数"）先拦下**。已在 `c49ce60` 把注释改成实测口径。

> **旧闸/新闸都是不可达兜底** —— 但文档说错了是事实，改了。

## 八、验收

| 判据 | 结果 |
|---|---|
| `a64_arch_test` | **7/7 PASS** |
| `a64_elf_container_test`（新） | **7/7 PASS** |
| `product_ab` | **215 组 0 差异** |
| `bootstrap --strict` | `[0]` 399.7 s / `[1]` 5.8 s / **[2] 109/109** / `[2.5]` / `[3]` 不动点 / `[3.5]` auto==j1 全 PASS |
| `a64_enc_diff` | **180/180**（编码器未回归） |
| 帧 | **未变**（298 / 65，与 HEAD 基线相同） |
| 文本门禁 | **8/8 PASS** |

## 九、A64 进度

| 阶段 | 状态 |
|---|---|
| A64-0 地基（arch 轴） | ✅ v5.22 |
| A64-1 编码器（97 函数，180/180 三方对拍） | ✅ v5.25 |
| **A64 ELF 容器（ET_DYN + 0x4000）** | ✅ **v5.30** |
| A64-1 后半（序言/尾声 + `_emit_ir_a64` + 最小 runtime） | 🔜 **10–14 人日的主体** |
| A64-2/3/4 | 后续 |

**现在"容器"这一块通了** —— 剩下的就是"往容器里填代码"。
