"""AutoShop 工程清单 (.hcp 等) 的加解密：Global.dll 里的 g_Encrypt / g_Decrypt，密钥 'SclSoftware'(11 字节)。

  解密：对第 i 字节(从 0 起)：若 i 为偶数先 b ^= (i & 0xFF)；再 b = (b - KEY[(i+1)%11]) & 0xFF
  加密：b = (b + KEY[(i+1)%11]) & 0xFF；若 i 为偶数再 b ^= (i & 0xFF)
"""
KEY = b'SclSoftware'

# 预计算 11 张 256B 加/减翻译表与偶字节 XOR 掩码 (纯 C 向量化，与逐字节算法完全等价)
_ADD_TABS = tuple(bytes((b + KEY[(k + 1) % 11]) & 0xFF for b in range(256)) for k in range(11))
_SUB_TABS = tuple(bytes((b - KEY[(k + 1) % 11]) & 0xFF for b in range(256)) for k in range(11))
_EVEN_MASK_128 = bytes((i * 2) & 0xFF for i in range(128))


def _xor_even_in_place(out):
    ev = out[0::2]
    n = len(ev)
    if not n:
        return
    reps, rem = divmod(n, 128)
    mask = _EVEN_MASK_128 * reps + _EVEN_MASK_128[:rem]
    x = int.from_bytes(ev, 'little') ^ int.from_bytes(mask, 'little')
    out[0::2] = x.to_bytes(n, 'little')


def decrypt(data):
    out = bytearray(data)
    _xor_even_in_place(out)
    for k in range(11):
        out[k::11] = out[k::11].translate(_SUB_TABS[k])
    return bytes(out)


def encrypt(data):
    out = bytearray(data)
    for k in range(11):
        out[k::11] = out[k::11].translate(_ADD_TABS[k])
    _xor_even_in_place(out)
    return bytes(out)


if __name__ == '__main__':
    import sys
    d = open(sys.argv[1], 'rb').read()
    p = decrypt(d)
    assert encrypt(p) == d
    sys.stdout.buffer.write(p)
