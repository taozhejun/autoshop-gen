"""功能块实例表 (功能块实例.fbi) 读写与登记。

文件 = CBaseData 头(135 字节, 版本 5.04) + CLVT 列表(4 项) = 前 217 字节，
       u32 实例数，每个实例一条记录，
       之后是"第二段"(又一个 AutoShop 头 + CLVT + u32 条目数 + 'inst.member' 条目，程序里引用到的实例成员；
       新建实例时 AutoShop 不改动这一段，这里原样保留)。

实例记录：
    u32 0x100, u32 0x100,
    CString 实例名, CString 成员串 "(名:=初值<0x07>注释, ...)"(按名字大写后排序，AutoShop 在"功能块实例"表里建的会填；
                                                         在调用对话框里新建的为空，两者都能编译),
    u32 x1  (新建当次保存为 0，之后 AutoShop 再存会变成 0x100；含义不明，两者都能用),
    u32 基址(0x0210_0000 + 位偏移，与变量表自动分配区共用一个地址空间),
    10 字节 0, CString FB 名, 8 字节 0xFF
"""
import re

import autoshop_ld as L

AUTO_BASE = 0x2100000
AREA_SPAN = 0x100000
HEAD_LEN = 217               # 135 字节头 + 82 字节 CLVT
_ELEM_BITS = {'BOOL': 1, 'BYTE': 8, 'INT': 16, 'DINT': 32, 'REAL': 32, 'IP': 32, 'POINTER': 32}


class Inst:
    def __init__(self, name, fb, base, members=b'', x1=0x100, a=0x100, b=0x100, z=b'\x00' * 10, ff=b'\xff' * 8):
        self.name, self.fb, self.base, self.members = _b(name), _b(fb), base, _b(members)
        self.x1, self.a, self.b, self.z, self.ff = x1, a, b, z, ff

    def __repr__(self):
        return f'Inst({self.name.decode("gbk")}, {self.fb.decode("gbk")}, bit {self.base - AUTO_BASE})'


def _b(s):
    return L.gbk_bytes(s)


class InstTable:
    def __init__(self, head, records, tail):
        self.head, self.records, self.tail = head, records, tail

    @classmethod
    def parse(cls, data):
        cm = L.ClassMap()
        r = L.Reader(data)
        L.read_header(r)
        L.read_lvt(r, cm)
        head = data[:r.p]
        n = r.u32()
        recs = []
        for _ in range(n):
            a, b = r.u32(), r.u32()
            name, mem = r.cstr(), r.cstr()
            x1, base = r.u32(), r.u32()
            z = r.raw(10)
            fb = r.cstr()
            ff = r.raw(8)
            recs.append(Inst(name, fb, base, mem, x1, a, b, z, ff))
        return cls(head, recs, data[r.p:])

    def dump(self):
        w = L.Writer()
        w.raw(self.head)
        w.u32(len(self.records))
        for x in self.records:
            w.u32(x.a)
            w.u32(x.b)
            w.cstr(x.name)
            w.cstr(x.members)
            w.u32(x.x1)
            w.u32(x.base)
            w.raw(x.z)
            w.cstr(x.fb)
            w.raw(x.ff)
        w.raw(self.tail)
        return w.bytes()

    def find(self, name):
        target = _b(name).upper()
        for x in self.records:
            if x.name.upper() == target:
                return x
        return None

    def add(self, name, fb, base, members=b'', x1=0):
        """追加一个实例(新建实例的样子：成员串空，x1=0)。"""
        if self.find(name) is not None:
            raise ValueError(f'实例名重复: {name}')
        x = Inst(name, fb, base, members, x1)
        self.records.append(x)
        return x


def _fmt_override(kind, val):
    if isinstance(val, bool):
        return b'ON' if (kind == 1 and val) else (b'OFF' if kind == 1 else (b'1' if val else b'0'))
    if kind == 32 and isinstance(val, (int, float)):
        return f'{float(val):.6f}'.encode('ascii')
    return L.gbk_bytes(str(val))


def member_list(rows, init_overrides=None):
    """按 FB 接口行生成成员串 "(名:=初值<0x07>注释, ...)"，按名字大写排序(与 AutoShop 在"功能块实例"表里建的一致)。
    init_overrides: 可选 dict {成员名: 实例级初值}，按大小写不敏感匹配。"""
    ov = {}
    if init_overrides:
        row_names = {r['name'].decode('gbk', 'replace').upper() for r in rows}
        for k, v in init_overrides.items():
            ku = k.upper()
            if ku not in row_names:
                raise ValueError(f'FB 实例初值覆盖了不存在的成员: {k}')
            ov[ku] = v
    items = sorted(rows, key=lambda r: r['name'].upper())

    def clean(c):          # FB 接口行的注释里可能带换行(FB_loca 就有)，成员串里 AutoShop 把它去掉
        return c.replace(b'\r', b'').replace(b'\n', b'')

    parts = []
    for r in items:
        rk = r['name'].decode('gbk', 'replace').upper()
        init_b = _fmt_override(r['kind'], ov[rk]) if rk in ov else r['init']
        parts.append(r['name'] + b':=' + init_b + b'\x07' + clean(r['comment']))
    return b'(' + b', '.join(parts) + b')'


def bits_min_bound(rows, struct_bits=None):
    """FB 实例占用位数的保守下界(用于 verify 校验，避免误报 AutoShop 紧凑打包的实例与相邻变量重叠)。"""
    scalar_bits = {1: 1, 0x2000: 8, 4: 16, 16: 32, 32: 32, 0x400: 32, 0x1000: 32, 0x4000: 32}
    total = 0
    for r in rows:
        k = r['kind']
        if k == 128:
            t = r['type'].decode('gbk', 'replace').upper()
            if '[' in t and t.endswith(']'):
                base, n = t[:-1].split('[', 1)
                bu = base.strip()
                parts = [int(x.strip()) for x in n.replace('][', ',').split(',') if x.strip().isdigit()]
                cnt = 1
                for p in parts:
                    cnt *= p
                if struct_bits and bu in struct_bits:
                    eb = struct_bits[bu]
                elif bu.startswith('STRING'):
                    m = re.search(r'(\d+)', bu)
                    eb = (int(m.group(1)) if m else 128) * 8
                else:
                    eb = _ELEM_BITS.get(bu, 16)
                total += eb * cnt
            else:
                total += 16
        elif k == 0x800:
            t = r['type'].decode('ascii', 'replace')
            m = re.search(r'(\d+)', t)
            total += (int(m.group(1)) if m else 128) * 8
        elif k == 0x40:
            sname = r['type'].decode('gbk', 'replace').upper()
            total += (struct_bits.get(sname, 16) if struct_bits else 16)
        elif k == 0x100:
            total += 32
        else:
            total += scalar_bits.get(k, 16)
    return max(16, -(-total // 16) * 16)


def bits_upper_bound(rows, struct_bits=None):
    """FB 实例占用位数的保守上界：每个标量按 32 位，数组/STRING/结构体按实际或保守位宽，最后 32 位对齐。"""
    total = 0
    for r in rows:
        k = r['kind']
        if k == 128:                       # 'INT[20]' / 'BYTE[16]' / 'MyStruct[4]'
            t = r['type'].decode('gbk', 'replace').upper()
            if '[' in t and t.endswith(']'):
                base, n = t[:-1].split('[', 1)
                bu = base.strip()
                parts = [int(x.strip()) for x in n.replace('][', ',').split(',') if x.strip().isdigit()]
                cnt = 1
                for p in parts:
                    cnt *= p
                if struct_bits and bu in struct_bits:
                    eb = struct_bits[bu]
                elif bu.startswith('STRING'):
                    m = re.search(r'(\d+)', bu)
                    eb = (int(m.group(1)) if m else 128) * 8
                else:
                    eb = _ELEM_BITS.get(bu, 32)
                total += eb * cnt
            else:
                total += 32
        elif k == 0x800:                   # STRING<n>
            t = r['type'].decode('ascii', 'replace')
            m = re.search(r'(\d+)', t)
            total += (int(m.group(1)) if m else 128) * 8
        elif k == 0x40:                    # STRUCT
            sname = r['type'].decode('gbk', 'replace').upper()
            total += (struct_bits.get(sname, 128) if struct_bits else 128)
        elif k == 0x100:                   # 嵌套 FB 实例
            total += 256
        else:
            total += 32
    return max(32, -(-total // 32) * 32)
