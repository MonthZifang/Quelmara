# v4.245 — 闭包的块尾表达式返回值

- 日期：2026-12-09
- 任务：**第一阶段「统一核心」** —— 并发/函数式原语扫描中的一处正确性 bug。
- 影响面：`bootstrap/qlmc/qlmc.qma` + 新夹具 `tests/selfhost/s58_closure.qma`。

## 发现

v4.244 扫 `parfor` 之后继续扫并发原语。`chan` 发现整个缺失（已建档
`07-gaps.md` §4.8），转而测闭包：

```quelmara
let f = fn(x: int) -> int { x * 2 }
print(f(21))
```

| | 结果 |
|---|---|
| stage-0 | ✅ `42` |
| qlmc | ❌ `0` |

**不是崩溃，是静默错误值。** 这类最危险 —— 程序能跑、结果错。

## 根因

`02-language.md` §6.5 的闭包规则写着：

> 返回值 | `-> T` 非 void 时**块尾表达式即返回值**；显式 `return` 等价

而 qlmc 的闭包合成只是：

```quelmara
let body = _block(p, pos)
p.fns.push(Fn { ..., body: body, ... })
```

块尾的 `S_EXPR`（`x * 2` 这个表达式语句）被当成普通语句丢掉，函数体走完
默认 `return 0`。反汇编出来的 lambda 体就是：

```
xor %r8d,%r8d        ; r8 = 0
mov %r8,%rax         ; 返回值 = 0
ret
```

形参 `x` 甚至被存进了 `%rbx`（`mov %rcx,%rbx`），然后完全没用上。

## 做法

在闭包合成时，若返回类型非 `void`，把语句链**最后一条** `S_EXPR` 改写成
`S_RETURN`：

```quelmara
if rt != TY_VOID {
    _tail_expr_to_return(p, body)
}
```

`_tail_expr_to_return` 沿 `nx` 链走到尾，只改最后一条、且只改 `S_EXPR`。
显式 `return` 的尾语句（`S_RETURN`）原样保留 —— 两种写法等价，与文档一致。

### 为什么不顺手把普通函数也改了

实测普通具名函数的块尾表达式：

```quelmara
fn f(x: int) -> int { x * 2 }
```

| | 结果 |
|---|---|
| stage-0 | `0` |
| qlmc | `0` |

**两侧一致地返回 0。** 文档 §6.5 那条规则写在「闭包」小节里，只约束闭包。
若顺手扩大到普通函数，就改变了既有代码的行为 —— 那是语义变更，
不是「统一核心」，得单独提案。

所以 `_tail_expr_to_return` **只在闭包合成路径上调用**，注释里写明了
这个边界。

## 验证

| 项 | 结果 |
|---|---|
| `fn(x) -> int { x * 2 }` | qlmc 现在 `42`，与 stage-0 一致 |
| 显式 `return` | 仍正常（`42`） |
| 多语句 + 块尾表达式 | `31`（`let y = x*3; y+1`） |
| `void` 闭包 | 不被改写（`7`） |
| 块尾是函数调用 | `40`（`double(x)`） |
| 普通函数的块尾表达式 | 两侧仍都是 `0`（未改变语义） |
| 新夹具 `s58_closure`（5 组） | 两侧**逐行一致** |
| `run_native_tests.sh` | **PASS=146 FAIL=0** |
| `qlmc_test.py` 差分 | **PASS=142 FAIL=0** |
| `bootstrap_test.py --strict` | **不动点 PASS**（897536 B，50/50 组） |
| 覆盖率 | **70/70** |

## 同时建档的两处缺口（本版**未修**）

### `chan[T]` / `select` 在 qlmc 上完全缺失

```quelmara
let ch = chan[int].open(4)    // stage-0 ✅ / qlmc ❌ "期望表达式"
```

`chan` 在 qlmc 里只是关键字（`K_CHAN`），parse 阶段没有任何分支处理它。
文档 §6.2 把 `send`/`recv`/`close` 列在内建方法表里、`07-gaps.md` §1 标着
✅，但**从来没标注"仅 stage-0"**。

已在 `02-language.md` 加上明确标注，完整建档在 `07-gaps.md` §4.8。
实现规模评估：需要新增类型码 `TY_CHAN`、运行库环形缓冲 + 自旋锁、
`select` 语法 —— 是一个完整语言特性，不该塞进「统一核心」的小版本里。

### 闭包**捕获**外部变量

```quelmara
let base = 100
let g = fn(x: int) -> int { x + base }    // qlmc: 未定义变量 base
```

stage-0 输出 `101`，qlmc 报错。文档 §6.5 完整描述了捕获语义（按值快照、
堆上环境、可逃逸），qlmc 的 `E_CLOSURE` lowering 里注释也写着
"本版没有捕获，env 恒为 0"。

这是**已知未实现**（不是新发现），规模也不小：要改 `E_CLOSURE` 的
环境分配、闭包调用的 `env` 传参、以及捕获变量的类型推断。

本版只修了「块尾表达式返回值」这一条，捕获仍欠。
