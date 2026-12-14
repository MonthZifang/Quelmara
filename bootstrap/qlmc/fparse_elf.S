// fparse_elf.S —— x86-64 ELF 运行库 `__fparse` 的**源汇编**（编译器里嵌的是它的字节）。
//
// 为什么单独存一份：qlmc.qma 里嵌的是 8 字节一组的机器码（`_fparse_elf_blob0..3`），
// 光看十六进制没法维护。这份 .S 是唯一事实来源，字节由它生成：
//
//     gcc -c -O0 fparse_elf.S -o /tmp/fparse_elf.o
//     objcopy -O binary --only-section=.text /tmp/fparse_elf.o /tmp/fparse_elf.bin
//     # 期望 672 字节（0x2a0 = 代码 0x1d0 + `ret` + 7 对齐 + 常量表 184 + 1e22 + 2^63）
//     sha256sum /tmp/fparse_elf.bin
//     # = 35e4a14e4266789bc957aeb6f54ae592f720109f25bb249d426f65c3d5f5ea88
//
// 约定（与 qlmc 运行库一致）：rcx = NUL 结尾十进制文本，rdx = 目标 double 槽；
// 返回 eax = 0；只碰易失寄存器，push/pop rsi、rdi、rbx；不调外部函数。
// 语义对齐 msvcrt `strtod`（PE 侧行为）：解析最长合法前缀；无数字 → ±0.0。
// 数值用 x87 80 位扩展精度：前 19 位有效数字进 u64，乘/除 10^k
//（|k| ≤ 22 用精确 double 常量表，更大指数按 1e22 分块）。
// 完整验证（对 glibc strtod 的百万级逐位对拍）见 ELF-STRTOD-REPORT.md。

// __fparse(const char *s /*rcx*/, double *dst /*rdx*/) -> eax=0
// 十进制文本 -> f64，语义对齐 strtod（解析最长合法前缀；无数字 -> 0.0）。
// 只用 x86-64 基整数 + x87（80 位扩展精度）——不调任何外部函数。
    .intel_syntax noprefix
    .text
    .globl __fparse_impl
    .type __fparse_impl, @function
__fparse_impl:
    push rbp
    mov  rbp, rsp
    sub  rsp, 32
    push rsi
    push rdi
    push rbx
    mov  rsi, rcx                 // rsi = p
    mov  rbx, rdx                 // rbx = dst（edi 被指数数字标志占用）
    xor  r8d, r8d                 // sign = 0
    xor  r9d, r9d                 // mant = 0
    xor  r10d, r10d               // sig  = 0
    xor  r11d, r11d               // exp10 = 0

    // ---- 跳过前导空白（strtod 语义；字面量里没有，防御性）----
.Lws:
    movzx eax, byte ptr [rsi]
    cmp  al, 32
    je   .Lws_adv
    cmp  al, 9
    jb   .Lsign
    cmp  al, 13
    ja   .Lsign
.Lws_adv:
    inc  rsi
    jmp  .Lws

    // ---- 符号 ----
.Lsign:
    cmp  al, '-'
    jne  .Lplus
    mov  r8d, 1
    inc  rsi
    jmp  .Lint
.Lplus:
    cmp  al, '+'
    jne  .Lint
    inc  rsi

    // ---- 整数部分 ----
.Lint:
    movzx eax, byte ptr [rsi]
    sub  eax, 48
    cmp  eax, 9
    ja   .Lafter_int
    cmp  r10d, 19
    jae  .Lint_drop
    test r10d, r10d
    jne  .Lint_acc
    test eax, eax
    jz   .Lint_next
.Lint_acc:
    lea  r9, [r9 + r9*4]
    lea  r9, [rax + r9*2]
    inc  r10d
    jmp  .Lint_next
.Lint_drop:
    inc  r11d                     // 丢掉的整数位 = 指数 +1
.Lint_next:
    inc  rsi
    jmp  .Lint

    // ---- 小数部分 ----
.Lafter_int:
    movzx eax, byte ptr [rsi]
    cmp  al, 46                   // '.'
    jne  .Lafter_frac
    inc  rsi
.Lfrac:
    movzx eax, byte ptr [rsi]
    sub  eax, 48
    cmp  eax, 9
    ja   .Lafter_frac
    cmp  r10d, 19
    jae  .Lfrac_next              // 超精度：丢弃，指数不变
    test r10d, r10d
    jne  .Lfrac_acc
    test eax, eax
    jz   .Lfrac_zero              // 前导零：只移标度
.Lfrac_acc:
    lea  r9, [r9 + r9*4]
    lea  r9, [rax + r9*2]
    inc  r10d
.Lfrac_zero:
    dec  r11d
.Lfrac_next:
    inc  rsi
    jmp  .Lfrac

    // ---- 指数部分（无数字则整体忽略，同 strtod 回退）----
.Lafter_frac:
    movzx eax, byte ptr [rsi]
    or   al, 32
    cmp  al, 101                  // 'e'
    jne  .Ldone
    inc  rsi
    xor  ecx, ecx                 // esign
    movzx eax, byte ptr [rsi]
    cmp  al, '-'
    jne  .Leplus
    mov  ecx, 1
    inc  rsi
    jmp  .Lexp
.Leplus:
    cmp  al, '+'
    jne  .Lexp
    inc  rsi
.Lexp:
    xor  edx, edx                 // ev
    xor  edi, edi                 // any digit
.Le_loop:
    movzx eax, byte ptr [rsi]
    sub  eax, 48
    cmp  eax, 9
    ja   .Le_done
    mov  edi, 1
    imul edx, edx, 10
    add  edx, eax
    cmp  edx, 100000
    jle  .Le_next
    mov  edx, 100000
.Le_next:
    inc  rsi
    jmp  .Le_loop
.Le_done:
    test edi, edi
    jz   .Ldone
    test ecx, ecx
    jnz  .Le_neg
    add  r11d, edx
    jmp  .Ldone
.Le_neg:
    sub  r11d, edx

    // ---- 值 = mant * 10^exp10 ----
.Ldone:
    test r9, r9
    jz   .Lzero
    cmp  r11d, 400
    jg   .Linf
    cmp  r11d, -400
    jl   .Lzero
    mov  rax, r9
    test rax, rax
    js   .Lbig
    mov  qword ptr [rbp-8], rax
    fild qword ptr [rbp-8]
    jmp  .Lhave
.Lbig:                            // mant >= 2^63：拆成 (m-2^63) + 2^63
    btr  rax, 63
    mov  qword ptr [rbp-8], rax
    fild qword ptr [rbp-8]
    fld  qword ptr [rip + .Lc2p63]
    faddp st(1), st(0)
.Lhave:
    mov  ecx, r11d
    test ecx, ecx
    jz   .Lstore
    lea  rdx, [rip + .Lpow10]
    js   .Lneg
.Lpos:
    cmp  ecx, 22
    jle  .Lpos_rem
    fld  qword ptr [rip + .Lc1e22]
    fmulp st(1), st(0)
    sub  ecx, 22
    jmp  .Lpos
.Lpos_rem:
    mov  eax, ecx
    fld  qword ptr [rdx + rax*8]
    fmulp st(1), st(0)
    jmp  .Lstore
.Lneg:
    neg  ecx
.Lneg_loop:
    cmp  ecx, 22
    jle  .Lneg_rem
    fld  qword ptr [rip + .Lc1e22]
    fdivp st(1), st(0)
    sub  ecx, 22
    jmp  .Lneg_loop
.Lneg_rem:
    mov  eax, ecx
    fld  qword ptr [rdx + rax*8]
    fdivp st(1), st(0)
.Lstore:
    test r8d, r8d
    jz   .Lstore2
    fchs
.Lstore2:
    fstp qword ptr [rbx]
    jmp  .Lret

.Lzero:
    fldz
    test r8d, r8d
    jz   .Lzero2
    fchs
.Lzero2:
    fstp qword ptr [rbx]
    jmp  .Lret

.Linf:                            // ±inf 位模式
    mov  rax, 0x7ff0000000000000
    test r8d, r8d
    jz   .Linf2
    bts  rax, 63
.Linf2:
    mov  qword ptr [rbx], rax

.Lret:
    xor  eax, eax
    pop  rbx
    pop  rdi
    pop  rsi
    mov  rsp, rbp
    pop  rbp
    ret
    .size __fparse_impl, .-__fparse_impl

    .p2align 3
.Lpow10:
    .quad 0x3ff0000000000000   // 1e0
    .quad 0x4024000000000000   // 1e1
    .quad 0x4059000000000000   // 1e2
    .quad 0x408f400000000000   // 1e3
    .quad 0x40c3880000000000   // 1e4
    .quad 0x40f86a0000000000   // 1e5
    .quad 0x412e848000000000   // 1e6
    .quad 0x416312d000000000   // 1e7
    .quad 0x4197d78400000000   // 1e8
    .quad 0x41cdcd6500000000   // 1e9
    .quad 0x4202a05f20000000   // 1e10
    .quad 0x42374876e8000000   // 1e11
    .quad 0x426d1a94a2000000   // 1e12
    .quad 0x42a2309ce5400000   // 1e13
    .quad 0x42d6bcc41e900000   // 1e14
    .quad 0x430c6bf526340000   // 1e15
    .quad 0x4341c37937e08000   // 1e16
    .quad 0x4376345785d8a000   // 1e17
    .quad 0x43abc16d674ec800   // 1e18
    .quad 0x43e158e460913d00   // 1e19
    .quad 0x4415af1d78b58c40   // 1e20
    .quad 0x444b1ae4d6e2ef50   // 1e21
    .quad 0x4480f0cf064dd592   // 1e22
.Lc1e22:
    .quad 0x4480f0cf064dd592   // 1e22（精确可表示）
.Lc2p63:
    .quad 0x43e0000000000000   // 2^63（精确可表示）
