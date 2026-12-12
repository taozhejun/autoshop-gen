"""结构体定义文件 (.stru)：用户自定义的结构体类型(DUT)。

布局(从 AutoShop 存的 str.stru / B1.stru 读出)：
  217 字节 = 头(5.01) + CLVT 表      (两个样本逐字节相同，直接作为模板)
  CString 结构体名, u32 0x40, u32 成员数
  每个成员: CString 类型串, u32 类型码, CString 成员名, CString 注释
    STRING<128> -> 类型串 'STRING<128>'，类型码 0x800
    基本类型      -> 类型串空，类型码 = 变量表类型码 (BYTE=0x2000 已见；BOOL/INT/DINT/REAL 为 1/4/16/32，按变量码推，未见过样本)
清单登记: FileType 31, ProgType 3, POUID -1, 文件名 <名>.stru；不进 folder.txt。
结构体变量在变量表里: a=b=0x40, 值串空, m1=0x101, m2=0xFFFFFFFF, 记录末尾多一个 CString 结构体名。
"""
import copy
import re

import autoshop_ld as L
import ld_template as T

STRUCT_CODE = 0x40
ARRAY_CODE = 0x80
ENUM_CODE = 0x4000
BASIC = {'BOOL': 1, 'INT': 4, 'DINT': 16, 'REAL': 32, 'POINTER': 0x400, 'IP': 0x1000, 'BYTE': 0x2000}
BASIC_BITS = {1: 1, 4: 16, 16: 32, 32: 32, 0x400: 32, 0x1000: 32, 0x2000: 8, 0x4000: 32}
VERIFIED = {'BYTE', 'STRING'}      # 样本里见过(B1 成员=BYTE 0x2000，str 成员=STRING<128> 0x800)；BOOL/INT/DINT/REAL 成员按变量码推，未见样本


def member_code(t, struct_names=None, enum_names=None):
    """成员类型 -> (类型串, 类型码)，支持基础类型、STRING<n>、成员数组(0x80)、嵌套结构体(0x40)与枚举(0x4000)。"""
    raw = t.strip()
    up = raw.upper()
    if '[' in up:
        m1 = re.fullmatch(r'([^\[]+)\[\s*(\d+)\s*\]', raw)
        m2 = re.fullmatch(r'([^\[]+)\[\s*(\d+)\s*,\s*(\d+)\s*\]', raw) or re.fullmatch(r'([^\[]+)\[\s*(\d+)\s*\]\[\s*(\d+)\s*\]', raw)
        if m1:
            base_raw = m1.group(1).strip()
            dims = (int(m1.group(2)),)
        elif m2:
            base_raw = m2.group(1).strip()
            dims = (int(m2.group(2)), int(m2.group(3)))
        else:
            raise ValueError(f'结构体数组成员格式错误(支持 T[N] / T[M,N] / T[M][N]): {t}')
        if any(d <= 0 for d in dims):
            raise ValueError(f'结构体数组成员长度必须为正整数: {t}')
        base_up = base_raw.upper()
        sm = re.fullmatch(r'STRING<(\d+)>|STRING\((\d+)\)|STRING', base_up)
        if base_up in BASIC:
            canon = base_up
        elif sm:
            slen = int(sm.group(1) or sm.group(2) or 128)
            if not (1 <= slen <= 255):
                raise ValueError(f'STRING 长度必须在 1..255，得到 {slen}')
            canon = f'STRING<{slen}>'
        elif enum_names and base_up in {e.upper() for e in enum_names}:
            canon = next(e for e in enum_names if e.upper() == base_up)
        elif struct_names and base_up in {s.upper() for s in struct_names}:
            canon = next(s for s in struct_names if s.upper() == base_up)
        else:
            raise ValueError(f'结构体数组成员不支持元素类型: {t}')
        dim_s = ','.join(str(d) for d in dims)
        return f'{canon}[{dim_s}]', ARRAY_CODE
    m = re.fullmatch(r'STRING<(\d+)>|STRING\((\d+)\)|STRING', up)
    if m:
        n = int(m.group(1) or m.group(2) or 128)
        if not (1 <= n <= 255):
            raise ValueError(f'STRING 长度必须在 1..255，得到 {n}')
        return f'STRING<{n}>', 0x800
    if up in BASIC:
        return '', BASIC[up]
    if enum_names:
        for en in enum_names:
            if en.upper() == up:
                return en, ENUM_CODE
    if struct_names:
        for sn in struct_names:
            if sn.upper() == up:
                return sn, STRUCT_CODE
    raise ValueError(f'结构体成员类型暂只支持 {sorted(BASIC)} / STRING<n> / 类型[N] / 已定义结构体 / 已定义枚举，得到 {t}')


def _string_bits(type_str):
    s = type_str.decode('ascii', 'replace') if isinstance(type_str, bytes) else str(type_str)
    m = re.search(r'(\d+)', s)
    n = int(m.group(1)) if m else 128
    return n * 8


def struct_bits(rows, known_structs=None):
    """估算结构体在自动分配区占用的位数（含保守对齐，不小于 AutoShop 实际分配值）。"""
    total = 0
    for _mn, ts, code, _cm in rows:
        if code == 0x800:
            bits, align = _string_bits(ts), 8
        elif code == STRUCT_CODE and known_structs:
            sname = (ts.decode('gbk', 'replace') if isinstance(ts, bytes) else str(ts)).upper()
            bits = known_structs.get(sname, 32)
            align = 16
        elif code == ARRAY_CODE:
            s = (ts.decode('gbk', 'replace') if isinstance(ts, bytes) else str(ts)).upper()
            if '[' in s and s.endswith(']'):
                base, n = s[:-1].split('[', 1)
                bu = base.strip()
                parts = [int(x.strip()) for x in n.replace('][', ',').split(',') if x.strip().isdigit()]
                cnt = 1
                for p in parts:
                    cnt *= p
                if bu in BASIC:
                    eb = BASIC_BITS[BASIC[bu]]
                elif bu.startswith('STRING'):
                    eb = _string_bits(bu)
                elif known_structs and bu in known_structs:
                    eb = known_structs[bu]
                else:
                    eb = 32
                bits = eb * cnt
                align = 16 if eb >= 16 else (8 if eb == 8 else 1)
            else:
                bits, align = 32, 16
        else:
            bits = BASIC_BITS.get(code, 32)
            align = min(bits, 32) if bits >= 8 else 1
        total = -(-total // align) * align + bits
    return max(16, -(-total // 16) * 16)


def build(name, members, struct_names=None, enum_names=None):
    """members: [(成员名, 类型, 注释)]；支持嵌套结构体(struct_names)与枚举(enum_names)成员。"""
    w = L.Writer()
    cm = L.ClassMap()
    h = L.read_header(L.Reader(T.HEADER))
    L.write_header(w, h)
    L.write_lvt(w, cm, copy.deepcopy(T.LVT))
    w.cstr(L.gbk_bytes(name))
    w.u32(STRUCT_CODE)
    w.u32(len(members))
    for m in members:
        mn, mt = m[0], m[1]
        cm_txt = m[2] if len(m) > 2 else ''
        if mt.strip().upper() == name.strip().upper():
            raise ValueError(f'结构体 {name} 不能直接递归包含自身')
        ts, code = member_code(mt, struct_names=struct_names, enum_names=enum_names)
        w.cstr(L.gbk_bytes(ts))
        w.u32(code)
        w.cstr(L.gbk_bytes(mn))
        w.cstr(L.gbk_bytes(cm_txt, allow_replace=True))
    return w.bytes()


def parse(data):
    r = L.Reader(data)
    cm = L.ClassMap()
    L.read_header(r)
    L.read_lvt(r, cm)
    name = r.cstr()
    code = r.u32()
    n = r.u32()
    rows = []
    for _ in range(n):
        ts = r.cstr()
        c = r.u32()
        mn = r.cstr()
        cm_txt = r.cstr()
        rows.append((mn, ts, c, cm_txt))
    if not r.eof():
        raise ValueError(f'.stru 尾部有 {len(data) - r.p} 字节未解析')
    return name, code, rows
