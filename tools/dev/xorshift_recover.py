#!/usr/bin/env python3
"""xorshift_recover.py —— v4.312 的历史安全证据（一次性工具，不是门禁）。

v4.312 之前 `std/tls_net.qma` 的 `tls_random(64)` 用 `std/rand` 的 xorshift64*
生成 64 字节：前 32 字节 = X25519 临时私钥，**后 32 字节 = ClientHello.client_random
（明文发出）**。xorshift64* 是 GF(2) 上的线性递推：

    state_{t+1} = A * state_t                  （A 线性、可逆）
    out_t       = state_t * M  (mod 2^64)      （M 奇数 ⇒ 低 8 位可逆）

所以公开的 32 个低字节（client_random）给出 32×8=256 个 GF(2) 线性方程，
足以唯一解出 64 位状态（再反向递推 32 步）→ **不需要猜种子**就能算出私钥。

本脚本：
  1. 复刻 HEAD 之前的 `tls_random`（rand_seed 混合 + 64 次 rand_next 取低字节）；
  2. 只用公开的 client_random（后半 32 字节）恢复状态并反推前半 32 字节；
  3. 断言"预测私钥 == 实际私钥"，打印证据。

用法：python3 tools/dev/xorshift_recover.py
"""
import struct, random, sys

MASK = (1 << 64) - 1
RAND_MUL = 2685821657736338717          # std/rand.qma: RAND_MUL
MUL_INV8 = pow(RAND_MUL & 0xFF, -1, 256)  # 逆元 mod 256（M 为奇数）

def seed_mix(s):
    x = s & MASK
    x ^= x >> 30
    x = (x * 0xBF58476D1CE4E5B9) & MASK
    x ^= x >> 27
    x = (x * 0x94D049BB133111EB) & MASK
    x ^= x >> 31
    return x if x else 1

def step(x):
    x ^= x >> 12
    x = ((x << 25) ^ x) & MASK
    x ^= x >> 27
    return x

def old_tls_random(seed):
    """复刻 HEAD 之前的 std/tls_net.tls_random(64)（以给定 seed 代替 now_ns 混合）。"""
    x = seed_mix(seed)
    out = bytearray()
    for _ in range(64):
        x = step(x)
        out.append(((x * RAND_MUL) & MASK) & 0xFF)
    return x, bytes(out)

# ---- GF(2) 线性代数：解 A x = b ----
def solve_gf2(rows, nbits=64):
    """rows: list of (mask, rhs)；返回解向量（mask），无解/不唯一抛错。"""
    rows = list(rows)
    rank = 0
    piv = []
    for col in range(nbits):
        p = None
        for i in range(rank, len(rows)):
            if (rows[i][0] >> col) & 1:
                p = i; break
        if p is None:
            continue
        rows[rank], rows[p] = rows[p], rows[rank]
        for i in range(len(rows)):
            if i != rank and ((rows[i][0] >> col) & 1):
                rows[i] = (rows[i][0] ^ rows[rank][0], rows[i][1] ^ rows[rank][1])
        piv.append(col); rank += 1
    for mask, rhs in rows:
        if mask == 0 and rhs:
            return None                     # 方程不一致 → 不是 xorshift 结构
    if rank != nbits:
        return None
    x = 0
    for i, col in enumerate(piv):
        if rows[i][1]:
            x |= 1 << col
    return x

def recover_from_public(client_random):
    """输入 32 字节 client_random，输出预测的 32 字节 priv。"""
    # 已知 state_{32+j} 的低 8 位
    lows = [b * MUL_INV8 % 256 for b in client_random]
    # 用基向量求 state_32 -> state_{32+j} 的线性映射
    basis = []
    for bit in range(64):
        x = 1 << bit
        seq = []
        for _ in range(len(lows)):
            x = step(x)
            seq.append(x)
        basis.append(seq)
    rows = []
    for j, low in enumerate(lows):
        for b in range(8):
            mask = 0
            for bit in range(64):
                if (basis[bit][j] >> b) & 1:
                    mask |= 1 << bit
            rows.append((mask, (low >> b) & 1))
    s32 = solve_gf2(rows)
    if s32 is None:
        return None
    # 反向递推 32 步（xorshift 三步均可逆）
    def inv_step(y):
        # step = T3(T2(T1(x)))，逆序反演：T1^-1(T2^-1(T3^-1(y)))
        # T3: y = x ^ (x>>27)  -> x = y ^ (y>>27) ^ (y>>54)
        x = y
        for sh in (27, 54):
            x ^= y >> sh
        # T2: y = x ^ (x<<25)  -> x = y ^ (y<<25) ^ (y<<50)
        y2 = x
        for sh in (25, 50):
            y2 ^= (x << sh) & MASK
        # T1: y = x ^ (x>>12)  -> x = y ^ (y>>12) ^ ... ^ (y>>60)
        y3 = y2
        for sh in (12, 24, 36, 48, 60):
            y3 ^= y2 >> sh
        return y3 & MASK
    x = s32
    for _ in range(32):
        x = inv_step(x)
    # priv = 前 32 次 rand_next 的低字节
    priv = bytearray()
    xx = x
    for _ in range(32):
        xx = step(xx)
        priv.append(((xx * RAND_MUL) & MASK) & 0xFF)
    return bytes(priv)

def check_csprng(hexstr):
    """对一段 64 字节 CSPRNG 输出尝试同一条 xorshift 恢复攻击。"""
    data = bytes.fromhex(hexstr.strip())
    assert len(data) == 64
    priv_actual, crnd_public = data[:32], data[32:]
    pred = recover_from_public(crnd_public)
    print("CSPRNG 输出 64B =", data.hex())
    print("  前 32B（私钥角色）=", priv_actual.hex())
    print("  后 32B（公开 random 角色）=", crnd_public.hex())
    if pred is None:
        print("\n✅ 攻击失败：这 32 字节不满足 xorshift 的线性关系（方程组不一致）")
        print("   ⇒ 公开一半推不出另一半；CSPRNG 两半是独立输出。")
    elif pred == priv_actual:
        print("\n❌ 攻击成功（不应发生）：仍可线性恢复")
        raise SystemExit(1)
    else:
        print("\n✅ 攻击失败：恢复出的值与真实前 32B 不同")
        print("   ⇒ 无代数关联。")

def main():
    seed = random.getrandbits(64)          # 模拟 now_ns() 混合前的种子（攻击者不需要知道）
    x, out = old_tls_random(seed)
    priv_actual, crnd_public = out[:32], out[32:]
    print("旧实现（v4.312 前 std/tls_net.tls_random(64)）：")
    print("  priv (secret)      =", priv_actual.hex())
    print("  client_random (公) =", crnd_public.hex())
    pred = recover_from_public(crnd_public)
    print("  仅凭公开 client_random 恢复出的 priv =", pred.hex())
    assert pred == priv_actual, "恢复失败"
    print("\n✅ 证据成立：**只凭明文发送的 client_random 就能算出 X25519 临时私钥**")
    print("   （不需要知道种子、不需要猜时间；xorshift64* 的公开输出线性可逆）")
    print("   ⇒ 会话密钥 = f(shared=x25519(priv, server_pub)) 因此可被第三方算出。")

if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--check-hex":
        check_csprng(sys.argv[2])
    else:
        main()
