# Quelmara 800 项任务清单

> 从 `std/` 模块表、`tests/` 文件表、`qlmc.qma` 内建名、`07-gaps` 条目、门禁清单、文档清单等**真实枚举**展开。
> **先读分类审计**：[`BACKLOG-AUDIT.md`](BACKLOG-AUDIT.md) 把 800 项分成 213 可直接执行 / 98 需要前置 / 2 太大 / 80 已过时 / 407 不可执行。
> **执行规则**：只从"可直接执行"里取；"需要前置"等前置解除；⛔/❌ 不再派工。完成一项 → 标 ✅ 并立刻从顶部取下一条。
> 每项流程：改代码 → 夹具 → 文本门禁 → 提交；版本/CHANGELOG 只在该线确实升版时做。
>
> 状态图例：⬜ 待做；✅ 完成（附短 SHA）；⛔ 已过时（主线已覆盖/已修）；❌ 不可执行（原因见右列与审计）。

| # | 类别 | 任务 | 状态 |
|---|---|---|---|
| 1 | A-ports | 移植/验证 std/aes 在 --target elf 下可用 | ⬜ |
| 2 | A-ports | 移植/验证 std/b64 在 --target elf 下可用 | ⬜ |
| 3 | A-ports | 移植/验证 std/blake2b 在 --target elf 下可用 | ⬜ |
| 4 | A-ports | 移植/验证 std/cli 在 --target elf 下可用 | ⬜ |
| 5 | A-ports | 移植/验证 std/cookie 在 --target elf 下可用 | ⬜ |
| 6 | A-ports | 移植/验证 std/core 在 --target elf 下可用 | ⬜ |
| 7 | A-ports | 移植/验证 std/crc64 在 --target elf 下可用 | ⬜ |
| 8 | A-ports | 移植/验证 std/csv 在 --target elf 下可用 | ⬜ |
| 9 | A-ports | 移植/验证 std/deque 在 --target elf 下可用 | ⬜ |
| 10 | A-ports | 移植/验证 std/ds 在 --target elf 下可用 | ⬜ |
| 11 | A-ports | 移植/验证 std/f64 在 --target elf 下可用 | ⬜ |
| 12 | A-ports | 移植/验证 std/fs 在 --target elf 下可用 | ⬜ |
| 13 | A-ports | 移植/验证 std/gen 在 --target elf 下可用 | ⬜ |
| 14 | A-ports | 移植/验证 std/gzip 在 --target elf 下可用 | ⬜ |
| 15 | A-ports | 移植/验证 std/hash 在 --target elf 下可用 | ⬜ |
| 16 | A-ports | 移植/验证 std/hex 在 --target elf 下可用 | ⬜ |
| 17 | A-ports | 移植/验证 std/http 在 --target elf 下可用 | ⬜ |
| 18 | A-ports | 移植/验证 std/http_chunk 在 --target elf 下可用 | ⬜ |
| 19 | A-ports | 移植/验证 std/httpc 在 --target elf 下可用 | ⬜ |
| 20 | A-ports | 移植/验证 std/httpc_net 在 --target elf 下可用 | ⬜ |
| 21 | A-ports | 移植/验证 std/httpdate 在 --target elf 下可用 | ⬜ |
| 22 | A-ports | 移植/验证 std/json 在 --target elf 下可用 | ⬜ |
| 23 | A-ports | 移植/验证 std/kv 在 --target elf 下可用 | ⬜ |
| 24 | A-ports | 移植/验证 std/log 在 --target elf 下可用 | ⬜ |
| 25 | A-ports | 移植/验证 std/logfile 在 --target elf 下可用 | ⬜ |
| 26 | A-ports | 移植/验证 std/lru 在 --target elf 下可用 | ⬜ |
| 27 | A-ports | 移植/验证 std/math 在 --target elf 下可用 | ⬜ |
| 28 | A-ports | 移植/验证 std/md5 在 --target elf 下可用 | ⬜ |
| 29 | A-ports | 移植/验证 std/mem 在 --target elf 下可用 | ⬜ |
| 30 | A-ports | 移植/验证 std/mime 在 --target elf 下可用 | ⬜ |
| 31 | A-ports | 移植/验证 std/multipart 在 --target elf 下可用 | ⬜ |
| 32 | A-ports | 移植/验证 std/net 在 --target elf 下可用 | ⬜ |
| 33 | A-ports | 移植/验证 std/p256 在 --target elf 下可用 | ⬜ |
| 34 | A-ports | 移植/验证 std/p384 在 --target elf 下可用 | ⬜ |
| 35 | A-ports | 移植/验证 std/park 在 --target elf 下可用 | ⬜ |
| 36 | A-ports | 移植/验证 std/park_linux 在 --target elf 下可用 | ⬜ |
| 37 | A-ports | 移植/验证 std/path 在 --target elf 下可用 | ⬜ |
| 38 | A-ports | 移植/验证 std/rand 在 --target elf 下可用 | ⬜ |
| 39 | A-ports | 移植/验证 std/rand_cs 在 --target elf 下可用 | ⬜ |
| 40 | A-ports | 移植/验证 std/regex 在 --target elf 下可用 | ⬜ |
| 41 | A-ports | 移植/验证 std/region 在 --target elf 下可用 | ⬜ |
| 42 | A-ports | 移植/验证 std/router 在 --target elf 下可用 | ⬜ |
| 43 | A-ports | 移植/验证 std/rsa 在 --target elf 下可用 | ⬜ |
| 44 | A-ports | 移植/验证 std/serialize 在 --target elf 下可用 | ⬜ |
| 45 | A-ports | 移植/验证 std/session 在 --target elf 下可用 | ⬜ |
| 46 | A-ports | 移植/验证 std/set 在 --target elf 下可用 | ⬜ |
| 47 | A-ports | 移植/验证 std/sha1 在 --target elf 下可用 | ⬜ |
| 48 | A-ports | 移植/验证 std/sha256 在 --target elf 下可用 | ⬜ |
| 49 | A-ports | 移植/验证 std/sha512 在 --target elf 下可用 | ⬜ |
| 50 | A-ports | 移植/验证 std/sort 在 --target elf 下可用 | ⬜ |
| 51 | A-ports | 移植/验证 std/sse 在 --target elf 下可用 | ⬜ |
| 52 | A-ports | 移植/验证 std/staticfile 在 --target elf 下可用 | ⬜ |
| 53 | A-ports | 移植/验证 std/str 在 --target elf 下可用 | ⬜ |
| 54 | A-ports | 移植/验证 std/sync 在 --target elf 下可用 | ⬜ |
| 55 | A-ports | 移植/验证 std/time 在 --target elf 下可用 | ⬜ |
| 56 | A-ports | 移植/验证 std/timer 在 --target elf 下可用 | ⬜ |
| 57 | A-ports | 移植/验证 std/tls13 在 --target elf 下可用 | ⬜ |
| 58 | A-ports | 移植/验证 std/tls_client 在 --target elf 下可用 | ⬜ |
| 59 | A-ports | 移植/验证 std/tls_net 在 --target elf 下可用 | ⬜ |
| 60 | A-ports | 移植/验证 std/ucore 在 --target elf 下可用 | ⬜ |
| 61 | A-ports | 移植/验证 std/url 在 --target elf 下可用 | ⬜ |
| 62 | A-ports | 移植/验证 std/utf8 在 --target elf 下可用 | ⬜ |
| 63 | A-ports | 移植/验证 std/uuid 在 --target elf 下可用 | ⬜ |
| 64 | A-ports | 移植/验证 std/ws 在 --target elf 下可用 | ⬜ |
| 65 | A-ports | 移植/验证 std/x25519 在 --target elf 下可用 | ⬜ |
| 66 | A-ports | 移植/验证 std/x509 在 --target elf 下可用 | ⬜ |
| 67 | A-ports | 移植/验证 std/x509roots 在 --target elf 下可用 | ⬜ |
| 68 | A-ports | 移植/验证 std/net_addr 在 --target elf 下可用 | ⬜ |
| 69 | A-ports | 移植/验证 std/net_core 在 --target elf 下可用 | ⬜ |
| 70 | A-ports | 移植/验证 std/net_dns 在 --target elf 下可用 | ⬜ |
| 71 | A-ports | 移植/验证 std/net_reactor 在 --target elf 下可用 | ⬜ |
| 72 | A-ports | 移植/验证 std/net_udp 在 --target elf 下可用 | ⬜ |
| 73 | A-ports | 移植/验证 std/net_udp6 在 --target elf 下可用 | ⬜ |
| 74 | B-diff | 把 tests/array_bounds.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 75 | B-diff | 把 tests/chan_close_fail.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 76 | B-diff | 把 tests/chan_double_close.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 77 | B-diff | 把 tests/dbg.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 78 | B-diff | 把 tests/dbg2.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 79 | B-diff | 把 tests/divmod.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 80 | B-diff | 把 tests/extern_decl.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 81 | B-diff | 把 tests/kv_fixture.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 82 | B-diff | 把 tests/log_streams.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 83 | B-diff | 把 tests/map_bounds.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 84 | B-diff | 把 tests/net_connect_linux.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 85 | B-diff | 把 tests/net_echo_linux.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 86 | B-diff | 把 tests/s_inline.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 87 | B-diff | 把 tests/s_inline_gen.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 88 | B-diff | 把 tests/s_lcg_branch_sound.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 89 | B-diff | 把 tests/s_load_endpoints.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 90 | B-diff | 把 tests/s_load_hoist.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 91 | B-diff | 把 tests/s_loop_induct_sound.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 92 | B-diff | 把 tests/s_nonneg_sound.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 93 | B-diff | 把 tests/s_pow2_mod.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 94 | B-diff | 把 tests/s_ref.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 95 | B-diff | 把 tests/s_tail_ret0.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 96 | B-diff | 把 tests/s_tail_self.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 97 | B-diff | 把 tests/s_temp_end_rebuild.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 98 | B-diff | 把 tests/s_thread_arg.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 99 | B-diff | 把 tests/s_unsigned_mod.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 100 | B-diff | 把 tests/s_unsigned_scope.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 101 | B-diff | 把 tests/selftest.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 102 | B-diff | 把 tests/slice_bounds.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 103 | B-diff | 把 tests/str_bounds.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 104 | B-diff | 把 tests/t1.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 105 | B-diff | 把 tests/t10.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 106 | B-diff | 把 tests/t100_interp.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 107 | B-diff | 把 tests/t101_bounds.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 108 | B-diff | 把 tests/t102_generic_impl.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 109 | B-diff | 把 tests/t103_generic_enum.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 110 | B-diff | 把 tests/t104_generic_enum_impl.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 111 | B-diff | 把 tests/t105_strorder.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 112 | B-diff | 把 tests/t106_weblib.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 113 | B-diff | 把 tests/t107_staticfile.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 114 | B-diff | 把 tests/t108_staticserve.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 115 | B-diff | 把 tests/t109_cookie.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 116 | B-diff | 把 tests/t11.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 117 | B-diff | 把 tests/t110_session.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 118 | B-diff | 把 tests/t111_multipart.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 119 | B-diff | 把 tests/t112_httpdate.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 120 | B-diff | 把 tests/t113_csv.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 121 | B-diff | 把 tests/t114_path.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 122 | B-diff | 把 tests/t115_derive.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 123 | B-diff | 把 tests/t115_uuid.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 124 | B-diff | 把 tests/t116_iface_multi.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 125 | B-diff | 把 tests/t116_ownview.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 126 | B-diff | 把 tests/t117_simdintdot.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 127 | B-diff | 把 tests/t118_iface_own.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 128 | B-diff | 把 tests/t119_doc.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 129 | B-diff | 把 tests/t119_drop.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 130 | B-diff | 把 tests/t12.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 131 | B-diff | 把 tests/t120_ffi.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 132 | B-diff | 把 tests/t121_syncmpmc.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 133 | B-diff | 把 tests/t122_syncport.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 134 | B-diff | 把 tests/t123_derive_enum.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 135 | B-diff | 把 tests/t124_macro.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 136 | B-diff | 把 tests/t125_refl_dyn.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 137 | B-diff | 把 tests/t126_closure.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 138 | B-diff | 把 tests/t127_kv.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 139 | B-diff | 把 tests/t128_mainret.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 140 | B-diff | 把 tests/t129_ds.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 141 | B-diff | 把 tests/t13.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 142 | B-diff | 把 tests/t130_router_dispatch.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 143 | B-diff | 把 tests/t131_log.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 144 | B-diff | 把 tests/t132_timer.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 145 | B-diff | 把 tests/t13_spawn.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 146 | B-diff | 把 tests/t14.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 147 | B-diff | 把 tests/t140_net6.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 148 | B-diff | 把 tests/t141_vecindex.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 149 | B-diff | 把 tests/t142_exitcode.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 150 | B-diff | 把 tests/t143_parshard.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 151 | B-diff | 把 tests/t144_licm_bytes.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 152 | B-diff | 把 tests/t145_licm_multiedge.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 153 | B-diff | 把 tests/t146_const_div.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 154 | B-diff | 把 tests/t147_itoa_magic.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 155 | B-diff | 把 tests/t148_f64_xmm.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 156 | B-diff | 把 tests/t149_store_back.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 157 | B-diff | 把 tests/t150_flag_loop.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 158 | B-diff | 把 tests/t151_interp_arith.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 159 | B-diff | 把 tests/t152_interp_control.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 160 | B-diff | 把 tests/t153_interp_fn.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 161 | B-diff | 把 tests/t154_interp_vec.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 162 | B-diff | 把 tests/t155_interp_struct.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 163 | B-diff | 把 tests/t156_interp_enum.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 164 | B-diff | 把 tests/t157_interp_closure.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 165 | B-diff | 把 tests/t158_chunk.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 166 | B-diff | 把 tests/t159_roots.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 167 | B-diff | 把 tests/t15_chan.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 168 | B-diff | 把 tests/t160_p384.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 169 | B-diff | 把 tests/t161_p384chain.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 170 | B-diff | 把 tests/t163_recvbatch.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 171 | B-diff | 把 tests/t164_sendall.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 172 | B-diff | 把 tests/t165_recvtimeout.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 173 | B-diff | 把 tests/t166_recvbulk.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 174 | B-diff | 把 tests/t167_sendtimeout.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 175 | B-diff | 把 tests/t168_httpc_bulk.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 176 | B-diff | 把 tests/t169_spin_wait.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 177 | B-diff | 把 tests/t16_arrays.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 178 | B-diff | 把 tests/t170_wg_park.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 179 | B-diff | 把 tests/t171_syscall.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 180 | B-diff | 把 tests/t172_park_linux.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 181 | B-diff | 把 tests/t173_udp6.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 182 | B-diff | 把 tests/t174_peer_ip.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 183 | B-diff | 把 tests/t175_rand_cs.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 184 | B-diff | 把 tests/t175_static_words.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 185 | B-diff | 把 tests/t176_slot0_share.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 186 | B-diff | 把 tests/t176_tls_policy.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 187 | B-diff | 把 tests/t177_tls_cv_gate.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 188 | B-diff | 把 tests/t177_ws_sse.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 189 | B-diff | 把 tests/t178_phi_copy.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 190 | B-diff | 把 tests/t179_arg_types.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 191 | B-diff | 把 tests/t17_result.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 192 | B-diff | 把 tests/t180_qlmc_builtins.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 193 | B-diff | 把 tests/t181_qlmc_lib.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 194 | B-diff | 把 tests/t182_qlmc_memdiff.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 195 | B-diff | 把 tests/t183_qlmc_vecpop.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 196 | B-diff | 把 tests/t184_qlmc_strptr.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 197 | B-diff | 把 tests/t185_qlmc_winsock.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 198 | B-diff | 把 tests/t186_qlmc_tcp.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 199 | B-diff | 把 tests/t187_qlmc_peer.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 200 | B-diff | 把 tests/t188_qlmc_udp.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 201 | B-diff | 把 tests/t189_qlmc_time.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 202 | B-diff | 把 tests/t190_qlmc_intcall.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 203 | B-diff | 把 tests/t191_qlmc_fileio.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 204 | B-diff | 把 tests/t192_qlmc_udp_send.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 205 | B-diff | 把 tests/t193_qlmc_udp6_send.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 206 | B-diff | 把 tests/t194_qlmc_syntax.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 207 | B-diff | 把 tests/t195_qlmc_strlen.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 208 | B-diff | 把 tests/t196_qlmc_strslice.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 209 | B-diff | 把 tests/t197_qlmc_thread.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 210 | B-diff | 把 tests/t198_qlmc_tcp_connect.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 211 | B-diff | 把 tests/t199_qlmc_mapiter.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⛔ 已过时：已在 CASES |
| 212 | B-diff | 把 tests/t19_option.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 213 | B-diff | 把 tests/t2.qma 纳入差分覆盖并判定：真分叉/平台差异/实现定义 | ⬜ |
| 214 | C-builtin | 审计内建 _qlm_argc 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 215 | C-builtin | 审计内建 _qlm_argv_at 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 216 | C-builtin | 审计内建 _qlm_interp_str 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 217 | C-builtin | 审计内建 aesenc 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 218 | C-builtin | 审计内建 aesenclast 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 219 | C-builtin | 审计内建 args 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 220 | C-builtin | 审计内建 atomic_add 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 221 | C-builtin | 审计内建 atomic_cas 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 222 | C-builtin | 审计内建 chr 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 223 | C-builtin | 审计内建 cores 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 224 | C-builtin | 审计内建 cpu_aes 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 225 | C-builtin | 审计内建 cpu_pclmul 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 226 | C-builtin | 审计内建 cstr 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 227 | C-builtin | 审计内建 eprint 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 228 | C-builtin | 审计内建 file_exists 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 229 | C-builtin | 审计内建 file_size 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 230 | C-builtin | 审计内建 fs_mkdir 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 231 | C-builtin | 审计内建 fs_remove 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 232 | C-builtin | 审计内建 heap_limit_mb 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 233 | C-builtin | 审计内建 heap_reserved_mb 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 234 | C-builtin | 审计内建 heap_set_limit_mb 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 235 | C-builtin | 审计内建 heap_used 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 236 | C-builtin | 审计内建 heap_used_mb 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 237 | C-builtin | 审计内建 mem_alloc 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 238 | C-builtin | 审计内建 mem_chr 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 239 | C-builtin | 审计内建 mem_cmp 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 240 | C-builtin | 审计内建 mem_copy 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 241 | C-builtin | 审计内建 mem_diff 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 242 | C-builtin | 审计内建 mem_free 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 243 | C-builtin | 审计内建 mem_load32 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 244 | C-builtin | 审计内建 mem_load64 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 245 | C-builtin | 审计内建 mem_load8 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 246 | C-builtin | 审计内建 mem_load_acq 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 247 | C-builtin | 审计内建 mem_move 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 248 | C-builtin | 审计内建 mem_ptr 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 249 | C-builtin | 审计内建 mem_store64 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 250 | C-builtin | 审计内建 mem_store8 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 251 | C-builtin | 审计内建 mem_store_rel 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 252 | C-builtin | 审计内建 mem_str 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 253 | C-builtin | 审计内建 mem_xchg 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 254 | C-builtin | 审计内建 mem_zero 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 255 | C-builtin | 审计内建 net_config 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 256 | C-builtin | 审计内建 now_ns 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 257 | C-builtin | 审计内建 pand 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 258 | C-builtin | 审计内建 pclmulqdq 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 259 | C-builtin | 审计内建 por 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 260 | C-builtin | 审计内建 pshufb 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 261 | C-builtin | 审计内建 pslldq 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 262 | C-builtin | 审计内建 psllq 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 263 | C-builtin | 审计内建 psllw 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 264 | C-builtin | 审计内建 psrldq 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 265 | C-builtin | 审计内建 psrlq 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 266 | C-builtin | 审计内建 psrlw 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 267 | C-builtin | 审计内建 read_text 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 268 | C-builtin | 审计内建 sleep_ms 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 269 | C-builtin | 审计内建 spin_hint 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 270 | C-builtin | 审计内建 static_word 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 271 | C-builtin | 审计内建 str_alloc 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 272 | C-builtin | 审计内建 str_from_bytes 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 273 | C-builtin | 审计内建 str_from_mem 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 274 | C-builtin | 审计内建 str_ptr 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 275 | C-builtin | 审计内建 substr 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 276 | C-builtin | 审计内建 syscall 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 277 | C-builtin | 审计内建 target_arch 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 278 | C-builtin | 审计内建 target_os 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 279 | C-builtin | 审计内建 tcp_accept 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 280 | C-builtin | 审计内建 tcp_close 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 281 | C-builtin | 审计内建 tcp_connect 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 282 | C-builtin | 审计内建 tcp_listen 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 283 | C-builtin | 审计内建 tcp_listen6 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 284 | C-builtin | 审计内建 tcp_peer_raw 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 285 | C-builtin | 审计内建 tcp_recv 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 286 | C-builtin | 审计内建 tcp_recv_to 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 287 | C-builtin | 审计内建 tcp_send 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 288 | C-builtin | 审计内建 tcp_send_n 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 289 | C-builtin | 审计内建 tcp_send_n_to 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 290 | C-builtin | 审计内建 thread_start 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 291 | C-builtin | 审计内建 thread_yield 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 292 | C-builtin | 审计内建 to_f64 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 293 | C-builtin | 审计内建 to_float 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 294 | C-builtin | 审计内建 to_int 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 295 | C-builtin | 审计内建 udp_bind 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 296 | C-builtin | 审计内建 udp_open 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 297 | C-builtin | 审计内建 udp_open6 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 298 | C-builtin | 审计内建 udp_recvfrom 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 299 | C-builtin | 审计内建 udp_recvfrom6 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 300 | C-builtin | 审计内建 udp_recvfrom6_to 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 301 | C-builtin | 审计内建 udp_recvfrom_to 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 302 | C-builtin | 审计内建 udp_sendto 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 303 | C-builtin | 审计内建 udp_sendto6 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 304 | C-builtin | 审计内建 wall_ms 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 305 | C-builtin | 审计内建 write_text 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 306 | C-builtin | 审计内建 xmm_load 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 307 | C-builtin | 审计内建 xmm_mov 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 308 | C-builtin | 审计内建 xmm_pxor 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 309 | C-builtin | 审计内建 xmm_store 两侧四格行为（边界/错误/大值/负数/空输入） | ⬜ |
| 310 | D-gaps | 处置 07-gaps 7.1：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 311 | D-gaps | 处置 07-gaps 7.10：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 312 | D-gaps | 处置 07-gaps 7.11：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 313 | D-gaps | 处置 07-gaps 7.12：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 314 | D-gaps | 处置 07-gaps 7.13：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 315 | D-gaps | 处置 07-gaps 7.14：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 316 | D-gaps | 处置 07-gaps 7.15：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 317 | D-gaps | 处置 07-gaps 7.16：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 318 | D-gaps | 处置 07-gaps 7.17：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 319 | D-gaps | 处置 07-gaps 7.18：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 320 | D-gaps | 处置 07-gaps 7.19：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 321 | D-gaps | 处置 07-gaps 7.2：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 322 | D-gaps | 处置 07-gaps 7.21：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 323 | D-gaps | 处置 07-gaps 7.22：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 324 | D-gaps | 处置 07-gaps 7.23：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 325 | D-gaps | 处置 07-gaps 7.24：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 326 | D-gaps | 处置 07-gaps 7.25：修/明确契约/登记平台差异 | ⬜ |
| 327 | D-gaps | 处置 07-gaps 7.26：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 328 | D-gaps | 处置 07-gaps 7.27：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 329 | D-gaps | 处置 07-gaps 7.28：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 330 | D-gaps | 处置 07-gaps 7.29：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 331 | D-gaps | 处置 07-gaps 7.3：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 332 | D-gaps | 处置 07-gaps 7.30：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 333 | D-gaps | 处置 07-gaps 7.31：修/明确契约/登记平台差异 | ⬜ |
| 334 | D-gaps | 处置 07-gaps 7.32：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 335 | D-gaps | 处置 07-gaps 7.33：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 336 | D-gaps | 处置 07-gaps 7.34：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 337 | D-gaps | 处置 07-gaps 7.35：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 338 | D-gaps | 处置 07-gaps 7.36：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 339 | D-gaps | 处置 07-gaps 7.37：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 340 | D-gaps | 处置 07-gaps 7.38：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 341 | D-gaps | 处置 07-gaps 7.39：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 342 | D-gaps | 处置 07-gaps 7.4：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 343 | D-gaps | 处置 07-gaps 7.40：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 344 | D-gaps | 处置 07-gaps 7.41：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 345 | D-gaps | 处置 07-gaps 7.42：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 346 | D-gaps | 处置 07-gaps 7.43：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 347 | D-gaps | 处置 07-gaps 7.44：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 348 | D-gaps | 处置 07-gaps 7.45：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 349 | D-gaps | 处置 07-gaps 7.46：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 350 | D-gaps | 处置 07-gaps 7.47：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 351 | D-gaps | 处置 07-gaps 7.48：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 352 | D-gaps | 处置 07-gaps 7.49：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 353 | D-gaps | 处置 07-gaps 7.5：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 354 | D-gaps | 处置 07-gaps 7.50：修/明确契约/登记平台差异 | ⬜ |
| 355 | D-gaps | 处置 07-gaps 7.51：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 356 | D-gaps | 处置 07-gaps 7.52：修/明确契约/登记平台差异 | ⬜ |
| 357 | D-gaps | 处置 07-gaps 7.53：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 358 | D-gaps | 处置 07-gaps 7.54：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 359 | D-gaps | 处置 07-gaps 7.55：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 360 | D-gaps | 处置 07-gaps 7.56：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 361 | D-gaps | 处置 07-gaps 7.57：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 362 | D-gaps | 处置 07-gaps 7.58：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 363 | D-gaps | 处置 07-gaps 7.59：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 364 | D-gaps | 处置 07-gaps 7.6：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 365 | D-gaps | 处置 07-gaps 7.60：修/明确契约/登记平台差异 | ⬜ |
| 366 | D-gaps | 处置 07-gaps 7.61：修/明确契约/登记平台差异 | ⬜ |
| 367 | D-gaps | 处置 07-gaps 7.62：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 368 | D-gaps | 处置 07-gaps 7.63：修/明确契约/登记平台差异 | ⬜ |
| 369 | D-gaps | 处置 07-gaps 7.64：修/明确契约/登记平台差异 | ⬜ |
| 370 | D-gaps | 处置 07-gaps 7.65：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 371 | D-gaps | 处置 07-gaps 7.66：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 372 | D-gaps | 处置 07-gaps 7.67：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 373 | D-gaps | 处置 07-gaps 7.68：修/明确契约/登记平台差异 | ❌ 不可执行：07-gaps 明确「不修」 |
| 374 | D-gaps | 处置 07-gaps 7.7：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 375 | D-gaps | 处置 07-gaps 7.8：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 376 | D-gaps | 处置 07-gaps 7.9：修/明确契约/登记平台差异 | ⛔ 已过时：07-gaps 已修/已定档 |
| 377 | E-gate | 门禁 check_docs：加一条它能抓但现在抓不到的假想回归，验证真会红 | ✅ f138a23 |
| 378 | E-gate | 门禁 check_names：加一条它能抓但现在抓不到的假想回归，验证真会红 | ✅ 6c99223 |
| 379 | E-gate | 门禁 check_origin：加一条它能抓但现在抓不到的假想回归，验证真会红 | ✅ 3c8abfb |
| 380 | E-gate | 门禁 check_cases：加一条它能抓但现在抓不到的假想回归，验证真会红 | ✅ e6174c7 |
| 381 | E-gate | 门禁 check_bad：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 382 | E-gate | 门禁 check_builtin_arity：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⛔ 已过时：已有 --self-test |
| 383 | E-gate | 门禁 check_op_names：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⛔ 已过时：已有 --self-test |
| 384 | E-gate | 门禁 check_static_words：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 385 | E-gate | 门禁 check_status_doc：加一条它能抓但现在抓不到的假想回归，验证真会红 | ✅ 574f425 |
| 386 | E-gate | 门禁 check_type_annot：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 387 | E-gate | 门禁 qlmc_coverage：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 388 | E-gate | 门禁 parallel_j4_gate：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 389 | E-gate | 门禁 elf_diff：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 390 | E-gate | 门禁 lexdiff：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 391 | E-gate | 门禁 parsediff：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 392 | E-gate | 门禁 irdiff：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 393 | E-gate | 门禁 emitdiff：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 394 | E-gate | 门禁 bodydiff：加一条它能抓但现在抓不到的假想回归，验证真会红 | ⬜ |
| 395 | F-doc | 核对 docs/02-language.md 第 1 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 396 | F-doc | 核对 docs/02-language.md 第 2 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 397 | F-doc | 核对 docs/02-language.md 第 3 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 398 | F-doc | 核对 docs/02-language.md 第 4 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 399 | F-doc | 核对 docs/02-language.md 第 5 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 400 | F-doc | 核对 docs/02-language.md 第 6 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 401 | F-doc | 核对 docs/02-language.md 第 7 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 402 | F-doc | 核对 docs/02-language.md 第 8 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 403 | F-doc | 核对 docs/03-stdlib.md 第 1 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 404 | F-doc | 核对 docs/03-stdlib.md 第 2 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 405 | F-doc | 核对 docs/03-stdlib.md 第 3 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 406 | F-doc | 核对 docs/03-stdlib.md 第 4 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 407 | F-doc | 核对 docs/03-stdlib.md 第 5 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 408 | F-doc | 核对 docs/03-stdlib.md 第 6 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 409 | F-doc | 核对 docs/03-stdlib.md 第 7 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 410 | F-doc | 核对 docs/03-stdlib.md 第 8 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 411 | F-doc | 核对 docs/04-compiler.md 第 1 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 412 | F-doc | 核对 docs/04-compiler.md 第 2 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 413 | F-doc | 核对 docs/04-compiler.md 第 3 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 414 | F-doc | 核对 docs/04-compiler.md 第 4 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 415 | F-doc | 核对 docs/04-compiler.md 第 5 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 416 | F-doc | 核对 docs/04-compiler.md 第 6 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 417 | F-doc | 核对 docs/04-compiler.md 第 7 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 418 | F-doc | 核对 docs/04-compiler.md 第 8 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 419 | F-doc | 核对 docs/05-toolchain.md 第 1 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 420 | F-doc | 核对 docs/05-toolchain.md 第 2 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 421 | F-doc | 核对 docs/05-toolchain.md 第 3 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 422 | F-doc | 核对 docs/05-toolchain.md 第 4 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 423 | F-doc | 核对 docs/05-toolchain.md 第 5 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 424 | F-doc | 核对 docs/05-toolchain.md 第 6 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 425 | F-doc | 核对 docs/05-toolchain.md 第 7 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 426 | F-doc | 核对 docs/05-toolchain.md 第 8 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 427 | F-doc | 核对 docs/06-status.md 第 1 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 428 | F-doc | 核对 docs/06-status.md 第 2 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 429 | F-doc | 核对 docs/06-status.md 第 3 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 430 | F-doc | 核对 docs/06-status.md 第 4 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 431 | F-doc | 核对 docs/06-status.md 第 5 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 432 | F-doc | 核对 docs/06-status.md 第 6 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 433 | F-doc | 核对 docs/06-status.md 第 7 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 434 | F-doc | 核对 docs/06-status.md 第 8 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 435 | F-doc | 核对 docs/07-gaps.md 第 1 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 436 | F-doc | 核对 docs/07-gaps.md 第 2 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 437 | F-doc | 核对 docs/07-gaps.md 第 3 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 438 | F-doc | 核对 docs/07-gaps.md 第 4 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 439 | F-doc | 核对 docs/07-gaps.md 第 5 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 440 | F-doc | 核对 docs/07-gaps.md 第 6 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 441 | F-doc | 核对 docs/07-gaps.md 第 7 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 442 | F-doc | 核对 docs/07-gaps.md 第 8 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 443 | F-doc | 核对 docs/08-handoff.md 第 1 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 444 | F-doc | 核对 docs/08-handoff.md 第 2 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 445 | F-doc | 核对 docs/08-handoff.md 第 3 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 446 | F-doc | 核对 docs/08-handoff.md 第 4 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 447 | F-doc | 核对 docs/08-handoff.md 第 5 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 448 | F-doc | 核对 docs/08-handoff.md 第 6 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 449 | F-doc | 核对 docs/08-handoff.md 第 7 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 450 | F-doc | 核对 docs/08-handoff.md 第 8 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 451 | F-doc | 核对 docs/00-convention.md 第 1 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 452 | F-doc | 核对 docs/00-convention.md 第 2 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 453 | F-doc | 核对 docs/00-convention.md 第 3 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 454 | F-doc | 核对 docs/00-convention.md 第 4 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 455 | F-doc | 核对 docs/00-convention.md 第 5 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 456 | F-doc | 核对 docs/00-convention.md 第 6 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 457 | F-doc | 核对 docs/00-convention.md 第 7 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 458 | F-doc | 核对 docs/00-convention.md 第 8 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 459 | F-doc | 核对 docs/09-unified-core.md 第 1 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 460 | F-doc | 核对 docs/09-unified-core.md 第 2 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 461 | F-doc | 核对 docs/09-unified-core.md 第 3 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 462 | F-doc | 核对 docs/09-unified-core.md 第 4 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 463 | F-doc | 核对 docs/09-unified-core.md 第 5 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 464 | F-doc | 核对 docs/09-unified-core.md 第 6 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 465 | F-doc | 核对 docs/09-unified-core.md 第 7 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 466 | F-doc | 核对 docs/09-unified-core.md 第 8 片与实现一致（找过期断言） | ❌ 不可执行：未定义「第 N 片」 |
| 467 | G-flow | 版本流程演练 #1：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 468 | G-flow | 版本流程演练 #2：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 469 | G-flow | 版本流程演练 #3：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 470 | G-flow | 版本流程演练 #4：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 471 | G-flow | 版本流程演练 #5：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 472 | G-flow | 版本流程演练 #6：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 473 | G-flow | 版本流程演练 #7：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 474 | G-flow | 版本流程演练 #8：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 475 | G-flow | 版本流程演练 #9：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 476 | G-flow | 版本流程演练 #10：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 477 | G-flow | 版本流程演练 #11：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 478 | G-flow | 版本流程演练 #12：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 479 | G-flow | 版本流程演练 #13：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 480 | G-flow | 版本流程演练 #14：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 481 | G-flow | 版本流程演练 #15：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 482 | G-flow | 版本流程演练 #16：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 483 | G-flow | 版本流程演练 #17：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 484 | G-flow | 版本流程演练 #18：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 485 | G-flow | 版本流程演练 #19：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 486 | G-flow | 版本流程演练 #20：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 487 | G-flow | 版本流程演练 #21：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 488 | G-flow | 版本流程演练 #22：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 489 | G-flow | 版本流程演练 #23：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 490 | G-flow | 版本流程演练 #24：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 491 | G-flow | 版本流程演练 #25：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 492 | G-flow | 版本流程演练 #26：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 493 | G-flow | 版本流程演练 #27：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 494 | G-flow | 版本流程演练 #28：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 495 | G-flow | 版本流程演练 #29：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 496 | G-flow | 版本流程演练 #30：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 497 | G-flow | 版本流程演练 #31：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 498 | G-flow | 版本流程演练 #32：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 499 | G-flow | 版本流程演练 #33：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 500 | G-flow | 版本流程演练 #34：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 501 | G-flow | 版本流程演练 #35：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 502 | G-flow | 版本流程演练 #36：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 503 | G-flow | 版本流程演练 #37：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 504 | G-flow | 版本流程演练 #38：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 505 | G-flow | 版本流程演练 #39：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 506 | G-flow | 版本流程演练 #40：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 507 | G-flow | 版本流程演练 #41：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 508 | G-flow | 版本流程演练 #42：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 509 | G-flow | 版本流程演练 #43：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 510 | G-flow | 版本流程演练 #44：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 511 | G-flow | 版本流程演练 #45：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 512 | G-flow | 版本流程演练 #46：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 513 | G-flow | 版本流程演练 #47：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 514 | G-flow | 版本流程演练 #48：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 515 | G-flow | 版本流程演练 #49：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 516 | G-flow | 版本流程演练 #50：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 517 | G-flow | 版本流程演练 #51：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 518 | G-flow | 版本流程演练 #52：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 519 | G-flow | 版本流程演练 #53：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 520 | G-flow | 版本流程演练 #54：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 521 | G-flow | 版本流程演练 #55：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 522 | G-flow | 版本流程演练 #56：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 523 | G-flow | 版本流程演练 #57：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 524 | G-flow | 版本流程演练 #58：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 525 | G-flow | 版本流程演练 #59：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 526 | G-flow | 版本流程演练 #60：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 527 | G-flow | 版本流程演练 #61：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 528 | G-flow | 版本流程演练 #62：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 529 | G-flow | 版本流程演练 #63：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 530 | G-flow | 版本流程演练 #64：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 531 | G-flow | 版本流程演练 #65：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 532 | G-flow | 版本流程演练 #66：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 533 | G-flow | 版本流程演练 #67：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 534 | G-flow | 版本流程演练 #68：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 535 | G-flow | 版本流程演练 #69：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 536 | G-flow | 版本流程演练 #70：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 537 | G-flow | 版本流程演练 #71：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 538 | G-flow | 版本流程演练 #72：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 539 | G-flow | 版本流程演练 #73：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 540 | G-flow | 版本流程演练 #74：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 541 | G-flow | 版本流程演练 #75：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 542 | G-flow | 版本流程演练 #76：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 543 | G-flow | 版本流程演练 #77：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 544 | G-flow | 版本流程演练 #78：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 545 | G-flow | 版本流程演练 #79：改代码→夹具→VERSION/CHANGELOG/06-status/07-gaps→门禁→提交→推送→CI 绿 | ❌ 不可执行：与 #1 重复，无独立产出 |
| 546 | H-audit | 审计 bench/speed 第 1 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 547 | H-audit | 审计 examples 第 1 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 548 | H-audit | 审计 std/net 第 1 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 549 | H-audit | 审计 std/tls 第 1 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 550 | H-audit | 审计 tests/selfhost 第 1 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 551 | H-audit | 审计 std/park 第 1 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 552 | H-audit | 审计 std/fs 第 1 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 553 | H-audit | 审计 std/kv 第 1 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 554 | H-audit | 审计 bench/speed 第 2 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 555 | H-audit | 审计 examples 第 2 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 556 | H-audit | 审计 std/net 第 2 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 557 | H-audit | 审计 std/tls 第 2 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 558 | H-audit | 审计 tests/selfhost 第 2 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 559 | H-audit | 审计 std/park 第 2 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 560 | H-audit | 审计 std/fs 第 2 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 561 | H-audit | 审计 std/kv 第 2 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 562 | H-audit | 审计 bench/speed 第 3 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 563 | H-audit | 审计 examples 第 3 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 564 | H-audit | 审计 std/net 第 3 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 565 | H-audit | 审计 std/tls 第 3 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 566 | H-audit | 审计 tests/selfhost 第 3 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 567 | H-audit | 审计 std/park 第 3 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 568 | H-audit | 审计 std/fs 第 3 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 569 | H-audit | 审计 std/kv 第 3 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 570 | H-audit | 审计 bench/speed 第 4 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 571 | H-audit | 审计 examples 第 4 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 572 | H-audit | 审计 std/net 第 4 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 573 | H-audit | 审计 std/tls 第 4 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 574 | H-audit | 审计 tests/selfhost 第 4 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 575 | H-audit | 审计 std/park 第 4 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 576 | H-audit | 审计 std/fs 第 4 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 577 | H-audit | 审计 std/kv 第 4 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 578 | H-audit | 审计 bench/speed 第 5 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 579 | H-audit | 审计 examples 第 5 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 580 | H-audit | 审计 std/net 第 5 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 581 | H-audit | 审计 std/tls 第 5 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 582 | H-audit | 审计 tests/selfhost 第 5 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 583 | H-audit | 审计 std/park 第 5 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 584 | H-audit | 审计 std/fs 第 5 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 585 | H-audit | 审计 std/kv 第 5 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 586 | H-audit | 审计 bench/speed 第 6 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 587 | H-audit | 审计 examples 第 6 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 588 | H-audit | 审计 std/net 第 6 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 589 | H-audit | 审计 std/tls 第 6 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 590 | H-audit | 审计 tests/selfhost 第 6 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 591 | H-audit | 审计 std/park 第 6 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 592 | H-audit | 审计 std/fs 第 6 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 593 | H-audit | 审计 std/kv 第 6 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 594 | H-audit | 审计 bench/speed 第 7 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 595 | H-audit | 审计 examples 第 7 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 596 | H-audit | 审计 std/net 第 7 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 597 | H-audit | 审计 std/tls 第 7 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 598 | H-audit | 审计 tests/selfhost 第 7 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 599 | H-audit | 审计 std/park 第 7 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 600 | H-audit | 审计 std/fs 第 7 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 601 | H-audit | 审计 std/kv 第 7 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 602 | H-audit | 审计 bench/speed 第 8 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 603 | H-audit | 审计 examples 第 8 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 604 | H-audit | 审计 std/net 第 8 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 605 | H-audit | 审计 std/tls 第 8 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 606 | H-audit | 审计 tests/selfhost 第 8 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 607 | H-audit | 审计 std/park 第 8 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 608 | H-audit | 审计 std/fs 第 8 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 609 | H-audit | 审计 std/kv 第 8 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 610 | H-audit | 审计 bench/speed 第 9 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 611 | H-audit | 审计 examples 第 9 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 612 | H-audit | 审计 std/net 第 9 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 613 | H-audit | 审计 std/tls 第 9 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 614 | H-audit | 审计 tests/selfhost 第 9 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 615 | H-audit | 审计 std/park 第 9 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 616 | H-audit | 审计 std/fs 第 9 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 617 | H-audit | 审计 std/kv 第 9 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 618 | H-audit | 审计 bench/speed 第 10 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 619 | H-audit | 审计 examples 第 10 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 620 | H-audit | 审计 std/net 第 10 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 621 | H-audit | 审计 std/tls 第 10 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 622 | H-audit | 审计 tests/selfhost 第 10 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 623 | H-audit | 审计 std/park 第 10 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 624 | H-audit | 审计 std/fs 第 10 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 625 | H-audit | 审计 std/kv 第 10 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 626 | H-audit | 审计 bench/speed 第 11 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 627 | H-audit | 审计 examples 第 11 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 628 | H-audit | 审计 std/net 第 11 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 629 | H-audit | 审计 std/tls 第 11 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 630 | H-audit | 审计 tests/selfhost 第 11 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 631 | H-audit | 审计 std/park 第 11 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 632 | H-audit | 审计 std/fs 第 11 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 633 | H-audit | 审计 std/kv 第 11 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 634 | H-audit | 审计 bench/speed 第 12 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 635 | H-audit | 审计 examples 第 12 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 636 | H-audit | 审计 std/net 第 12 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 637 | H-audit | 审计 std/tls 第 12 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 638 | H-audit | 审计 tests/selfhost 第 12 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 639 | H-audit | 审计 std/park 第 12 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 640 | H-audit | 审计 std/fs 第 12 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 641 | H-audit | 审计 std/kv 第 12 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 642 | H-audit | 审计 bench/speed 第 13 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 643 | H-audit | 审计 examples 第 13 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 644 | H-audit | 审计 std/net 第 13 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 645 | H-audit | 审计 std/tls 第 13 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 646 | H-audit | 审计 tests/selfhost 第 13 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 647 | H-audit | 审计 std/park 第 13 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 648 | H-audit | 审计 std/fs 第 13 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 649 | H-audit | 审计 std/kv 第 13 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 650 | H-audit | 审计 bench/speed 第 14 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 651 | H-audit | 审计 examples 第 14 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 652 | H-audit | 审计 std/net 第 14 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 653 | H-audit | 审计 std/tls 第 14 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 654 | H-audit | 审计 tests/selfhost 第 14 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 655 | H-audit | 审计 std/park 第 14 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 656 | H-audit | 审计 std/fs 第 14 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 657 | H-audit | 审计 std/kv 第 14 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 658 | H-audit | 审计 bench/speed 第 15 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 659 | H-audit | 审计 examples 第 15 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 660 | H-audit | 审计 std/net 第 15 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 661 | H-audit | 审计 std/tls 第 15 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 662 | H-audit | 审计 tests/selfhost 第 15 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 663 | H-audit | 审计 std/park 第 15 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 664 | H-audit | 审计 std/fs 第 15 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 665 | H-audit | 审计 std/kv 第 15 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 666 | H-audit | 审计 bench/speed 第 16 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 667 | H-audit | 审计 examples 第 16 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 668 | H-audit | 审计 std/net 第 16 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 669 | H-audit | 审计 std/tls 第 16 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 670 | H-audit | 审计 tests/selfhost 第 16 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 671 | H-audit | 审计 std/park 第 16 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 672 | H-audit | 审计 std/fs 第 16 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 673 | H-audit | 审计 std/kv 第 16 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 674 | H-audit | 审计 bench/speed 第 17 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 675 | H-audit | 审计 examples 第 17 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 676 | H-audit | 审计 std/net 第 17 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 677 | H-audit | 审计 std/tls 第 17 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 678 | H-audit | 审计 tests/selfhost 第 17 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 679 | H-audit | 审计 std/park 第 17 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 680 | H-audit | 审计 std/fs 第 17 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 681 | H-audit | 审计 std/kv 第 17 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 682 | H-audit | 审计 bench/speed 第 18 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 683 | H-audit | 审计 examples 第 18 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 684 | H-audit | 审计 std/net 第 18 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 685 | H-audit | 审计 std/tls 第 18 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 686 | H-audit | 审计 tests/selfhost 第 18 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 687 | H-audit | 审计 std/park 第 18 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 688 | H-audit | 审计 std/fs 第 18 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 689 | H-audit | 审计 std/kv 第 18 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 690 | H-audit | 审计 bench/speed 第 19 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 691 | H-audit | 审计 examples 第 19 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 692 | H-audit | 审计 std/net 第 19 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 693 | H-audit | 审计 std/tls 第 19 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 694 | H-audit | 审计 tests/selfhost 第 19 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 695 | H-audit | 审计 std/park 第 19 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 696 | H-audit | 审计 std/fs 第 19 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 697 | H-audit | 审计 std/kv 第 19 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 698 | H-audit | 审计 bench/speed 第 20 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 699 | H-audit | 审计 examples 第 20 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 700 | H-audit | 审计 std/net 第 20 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 701 | H-audit | 审计 std/tls 第 20 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 702 | H-audit | 审计 tests/selfhost 第 20 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 703 | H-audit | 审计 std/park 第 20 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 704 | H-audit | 审计 std/fs 第 20 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 705 | H-audit | 审计 std/kv 第 20 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 706 | H-audit | 审计 bench/speed 第 21 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 707 | H-audit | 审计 examples 第 21 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 708 | H-audit | 审计 std/net 第 21 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 709 | H-audit | 审计 std/tls 第 21 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 710 | H-audit | 审计 tests/selfhost 第 21 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 711 | H-audit | 审计 std/park 第 21 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 712 | H-audit | 审计 std/fs 第 21 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 713 | H-audit | 审计 std/kv 第 21 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 714 | H-audit | 审计 bench/speed 第 22 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 715 | H-audit | 审计 examples 第 22 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 716 | H-audit | 审计 std/net 第 22 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 717 | H-audit | 审计 std/tls 第 22 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 718 | H-audit | 审计 tests/selfhost 第 22 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 719 | H-audit | 审计 std/park 第 22 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 720 | H-audit | 审计 std/fs 第 22 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 721 | H-audit | 审计 std/kv 第 22 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 722 | H-audit | 审计 bench/speed 第 23 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 723 | H-audit | 审计 examples 第 23 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 724 | H-audit | 审计 std/net 第 23 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 725 | H-audit | 审计 std/tls 第 23 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 726 | H-audit | 审计 tests/selfhost 第 23 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 727 | H-audit | 审计 std/park 第 23 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 728 | H-audit | 审计 std/fs 第 23 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 729 | H-audit | 审计 std/kv 第 23 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 730 | H-audit | 审计 bench/speed 第 24 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 731 | H-audit | 审计 examples 第 24 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 732 | H-audit | 审计 std/net 第 24 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 733 | H-audit | 审计 std/tls 第 24 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 734 | H-audit | 审计 tests/selfhost 第 24 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 735 | H-audit | 审计 std/park 第 24 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 736 | H-audit | 审计 std/fs 第 24 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 737 | H-audit | 审计 std/kv 第 24 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 738 | H-audit | 审计 bench/speed 第 25 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 739 | H-audit | 审计 examples 第 25 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 740 | H-audit | 审计 std/net 第 25 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 741 | H-audit | 审计 std/tls 第 25 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 742 | H-audit | 审计 tests/selfhost 第 25 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 743 | H-audit | 审计 std/park 第 25 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 744 | H-audit | 审计 std/fs 第 25 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 745 | H-audit | 审计 std/kv 第 25 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 746 | H-audit | 审计 bench/speed 第 26 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 747 | H-audit | 审计 examples 第 26 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 748 | H-audit | 审计 std/net 第 26 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 749 | H-audit | 审计 std/tls 第 26 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 750 | H-audit | 审计 tests/selfhost 第 26 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 751 | H-audit | 审计 std/park 第 26 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 752 | H-audit | 审计 std/fs 第 26 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 753 | H-audit | 审计 std/kv 第 26 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 754 | H-audit | 审计 bench/speed 第 27 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 755 | H-audit | 审计 examples 第 27 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 756 | H-audit | 审计 std/net 第 27 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 757 | H-audit | 审计 std/tls 第 27 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 758 | H-audit | 审计 tests/selfhost 第 27 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 759 | H-audit | 审计 std/park 第 27 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 760 | H-audit | 审计 std/fs 第 27 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 761 | H-audit | 审计 std/kv 第 27 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 762 | H-audit | 审计 bench/speed 第 28 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 763 | H-audit | 审计 examples 第 28 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 764 | H-audit | 审计 std/net 第 28 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 765 | H-audit | 审计 std/tls 第 28 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 766 | H-audit | 审计 tests/selfhost 第 28 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 767 | H-audit | 审计 std/park 第 28 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 768 | H-audit | 审计 std/fs 第 28 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 769 | H-audit | 审计 std/kv 第 28 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 770 | H-audit | 审计 bench/speed 第 29 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 771 | H-audit | 审计 examples 第 29 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 772 | H-audit | 审计 std/net 第 29 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 773 | H-audit | 审计 std/tls 第 29 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 774 | H-audit | 审计 tests/selfhost 第 29 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 775 | H-audit | 审计 std/park 第 29 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 776 | H-audit | 审计 std/fs 第 29 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 777 | H-audit | 审计 std/kv 第 29 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 778 | H-audit | 审计 bench/speed 第 30 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 779 | H-audit | 审计 examples 第 30 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 780 | H-audit | 审计 std/net 第 30 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 781 | H-audit | 审计 std/tls 第 30 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 782 | H-audit | 审计 tests/selfhost 第 30 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 783 | H-audit | 审计 std/park 第 30 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 784 | H-audit | 审计 std/fs 第 30 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 785 | H-audit | 审计 std/kv 第 30 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 786 | H-audit | 审计 bench/speed 第 31 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 787 | H-audit | 审计 examples 第 31 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 788 | H-audit | 审计 std/net 第 31 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 789 | H-audit | 审计 std/tls 第 31 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 790 | H-audit | 审计 tests/selfhost 第 31 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 791 | H-audit | 审计 std/park 第 31 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 792 | H-audit | 审计 std/fs 第 31 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 793 | H-audit | 审计 std/kv 第 31 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 794 | H-audit | 审计 bench/speed 第 32 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 795 | H-audit | 审计 examples 第 32 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 796 | H-audit | 审计 std/net 第 32 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 797 | H-audit | 审计 std/tls 第 32 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 798 | H-audit | 审计 tests/selfhost 第 32 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 799 | H-audit | 审计 std/park 第 32 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
| 800 | H-audit | 审计 std/fs 第 32 批：四格/错误路径/边界值/静默错值 | ❌ 不可执行：批次未定义，无可判定产出 |
