"""全局变量表 (.gvt) 读写。

文件 = CBaseData 头(135 字节, 版本 5.04) + CLVTList(4 项, 与梯形图相同) + u32 变量数 + 变量记录。
变量记录（无类名标签，裸序列化）：
    u32 a, u32 b          类型码(两份相同)：1 BOOL, 4 INT, 16 DINT, 32 REAL, 128 数组
    CString 名称, CString 初值
    u32 m1                0x101 普通 / 0x102 保持(掉电保持)
    u32 m2                地址：自动分配区 0x0210_0000+位偏移；D n -> 0x400000+n*16；R n -> 0x500000+n*16；
                          保持区 0x0200_0000+位偏移；B n 另见 addr 字符串
    CString 注释(GBK), CString 地址串('D1050'/'R0'/'B11'，自动分配为空)
    u32 t1, u32 t2        恒为 0
    数组(a==128)再跟 13 字节：u8 0, u32 128, u32 元素类型码, u32 元素个数
数组初值写法 '[10(0)]'(10 个 0) 或 '[0, 0, ...]'，逐元素注释用 0x07 分隔(原样保留)。
所有字符串保持原始字节(GBK)，保证逐字节往返。
"""
import copy
import re

import autoshop_ld as L

T_BOOL, T_INT, T_DINT, T_REAL, T_ARRAY = 1, 4, 16, 32, 128
T_STRUCT = 0x40                      # 结构体变量(a=b=0x40, m2=0xFFFFFFFF, 末尾跟结构体名)
T_POINTER = 0x400                    # POINTER 指针(32位, InterfaceMgr.dll CDataType::GetBasicTypeByName)
T_STRING = 0x800                     # STRING 变量: 值串空, m2=0xFFFFFFFF, 末尾跟类型串 'STRING<128>' + u32 0x800
T_IP = 0x1000                        # IP 地址(32位, 默认 '192.168.1.0', InterfaceMgr.dll)
T_BYTE = 0x2000                      # BYTE(8位, 值 '0', m2=0xFFFFFFFF, 无尾)
T_ENUM = 0x4000                      # ENUM 枚举(32位, m2=0xFFFFFFFF, 末尾跟枚举类型名, H530SysResMgr.dll 0x10018c71)
_ARRAY_TYPED_ELEMS = (T_STRUCT, T_STRING, T_ENUM, 0x100)  # CH530ArrayType_HC::Serialize 末尾附加 CString 类型名
TYPE_NAMES = {
    'BOOL': T_BOOL, 'BYTE': T_BYTE, 'INT': T_INT, 'DINT': T_DINT, 'REAL': T_REAL,
    'IP': T_IP, 'POINTER': T_POINTER,
}
BITS = {T_BOOL: 1, T_BYTE: 8, T_INT: 16, T_DINT: 32, T_REAL: 32, T_IP: 32, T_POINTER: 32, T_ENUM: 32}
DEFAULT_INIT = {
    T_BOOL: 'OFF', T_BYTE: '0', T_INT: '0', T_DINT: '0', T_REAL: '0.000000',
    T_IP: '192.168.1.0', T_POINTER: '0',
}
AUTO_BASE = 0x2100000
RETAIN_BASE = 0x2000000
AREA_SPAN = 0x100000
UNALLOC = 0xFFFFFFFF

_ADDR_RE = re.compile(r'^(?:[XY][0-7]+|[MDSTCRBWLF]\d+(?:\.\d+)?|(?:SM|SD|HD|HM|HS|HT|HC|SW|SB)\d+(?:\.\d+)?)$', re.I)


def addr_to_m2(addr):
    """软元件地址串('D1050'/'R0'/'M100'/'B11'等) -> m2 字段值。
    已实测 D/R 的编码规则；其余软元件写 UNALLOC(0xFFFFFFFF) 交由 AutoShop 编译时按 addr 解析。"""
    s = addr.strip().upper()
    if not _ADDR_RE.match(s):
        raise ValueError(f'无效的软元件固定地址: {addr!r}')
    if re.fullmatch(r'D\d+', s):
        return 0x400000 + int(s[1:]) * 16
    if re.fullmatch(r'R\d+', s):
        return 0x500000 + int(s[1:]) * 16
    return UNALLOC


def var_bits(v, struct_bits=None):
    """单条变量记录占用的位数，支持 BOOL/BYTE/INT/DINT/REAL/ARRAY/STRING/STRUCT 及未知类型兜底。"""
    a = v['a']
    if a == T_ARRAY:
        elem, cnt = v['arr'][2], v['arr'][3]
        if elem == T_STRUCT:
            if struct_bits:
                st = v.get('stype', b'')
                sname = (st.decode('gbk', 'replace') if isinstance(st, bytes) else str(st)).upper()
                if sname in struct_bits:
                    return struct_bits[sname] * cnt
            return 128 * cnt
        if elem == T_STRING:
            st = v.get('stype', b'STRING<128>')
            s = st.decode('ascii', 'replace') if isinstance(st, bytes) else str(st)
            m = re.search(r'(\d+)', s)
            return (int(m.group(1)) if m else 128) * 8 * cnt
        return BITS.get(elem, 32) * cnt
    if a == T_STRING:
        st = v.get('stype', b'STRING<128>')
        s = st.decode('ascii', 'replace') if isinstance(st, bytes) else str(st)
        m = re.search(r'(\d+)', s)
        return (int(m.group(1)) if m else 128) * 8
    if a == T_STRUCT:
        if struct_bits:
            st = v.get('stype', b'')
            sname = (st.decode('gbk', 'replace') if isinstance(st, bytes) else str(st)).upper()
            if sname in struct_bits:
                return struct_bits[sname]
        return 128
    return BITS.get(a, 32)


def _hdr_ver_str(hdr):
    return hdr['ver'].rstrip(b'\x00').decode('ascii', 'ignore')


def _needs_ver507(vars_list):
    for v in vars_list:
        if v['a'] == T_ARRAY:
            if v['arr'][2] == T_ENUM:
                return True
            a2 = v.get('arr_2d')
            if a2 and a2[0]:
                return True
    return False


def parse(data):
    cm = L.ClassMap()
    r = L.Reader(data)
    f = {'header': L.read_header(r), 'lvt': L.read_lvt(r, cm)}
    ver = _hdr_ver_str(f['header'])
    n = r.u32()
    f['vars'] = []
    for _ in range(n):
        v = {
            'a': r.u32(), 'b': r.u32(), 'name': r.cstr(), 'val': r.cstr(),
            'm1': r.u32(), 'm2': r.u32(), 'cm': r.cstr(), 'addr': r.cstr(),
            't1': r.u32(), 't2': r.u32(),
        }
        if v['a'] == T_ARRAY:
            v['arr'] = (r.u8(), r.u32(), r.u32(), r.u32())
            e = v['arr'][2]
            if e in (T_STRUCT, T_STRING, 0x100) or (e == 0 and ver > '5.04') or (e == T_ENUM and ver > '5.06'):
                v['stype'] = r.cstr()
            if ver > '5.05':
                v['arr_2d'] = (r.u32(), r.u32(), r.u32())
        elif v['a'] in (T_STRUCT, T_ENUM):
            v['stype'] = r.cstr()
        elif v['a'] == T_STRING:
            v['stype'] = r.cstr()
            v['sx'] = r.u32()                      # STRING 记录类型串后多一个 u32，样本里恒为 0x800
        f['vars'].append(v)
    if not r.eof():
        f['trailer'] = r.raw(len(data) - r.p)
    return f


def dump(f):
    cm = L.ClassMap()
    w = L.Writer()
    hdr = f['header']
    ver = _hdr_ver_str(hdr)
    if _needs_ver507(f['vars']) and ver <= '5.06':
        hdr = dict(hdr)
        hdr['ver'] = b'5.07\x00'
        ver = '5.07'
    L.write_header(w, hdr)
    L.write_lvt(w, cm, f['lvt'])
    w.u32(len(f['vars']))
    for v in f['vars']:
        w.u32(v['a'])
        w.u32(v['b'])
        w.cstr(v['name'])
        w.cstr(v['val'])
        w.u32(v['m1'])
        w.u32(v['m2'])
        w.cstr(v['cm'])
        w.cstr(v['addr'])
        w.u32(v['t1'])
        w.u32(v['t2'])
        if v['a'] == T_ARRAY:
            u, k, e, c = v['arr']
            w.u8(u)
            w.u32(k)
            w.u32(e)
            w.u32(c)
            if e in (T_STRUCT, T_STRING, 0x100) or (e == 0 and ver > '5.04') or (e == T_ENUM and ver > '5.06'):
                w.cstr(v['stype'])
            if ver > '5.05':
                is_2d, d1, d2 = v.get('arr_2d', (0, 0, 0))
                w.u32(is_2d)
                w.u32(d1)
                w.u32(d2)
        elif v['a'] in (T_STRUCT, T_ENUM):
            w.cstr(v['stype'])
        elif v['a'] == T_STRING:
            w.cstr(v['stype'])
            w.u32(v['sx'])
    if 'trailer' in f:
        w.raw(f['trailer'])
    return w.bytes()


# ---------------------------------------------------------------- 生成
def _b(s, allow_replace=False):
    return L.gbk_bytes(s, allow_replace=allow_replace)


def _fmt_init(code, init, for_array=False):
    if init is None:
        v = DEFAULT_INIT[code]
        return v.replace('0.000000', '0.0') if for_array else v
    if isinstance(init, bool):
        if code == T_BOOL:
            return 'ON' if init else 'OFF'
        return '1' if init else '0'
    if code == T_REAL and isinstance(init, (int, float)):
        return str(float(init)) if for_array else f'{float(init):.6f}'
    return str(init)


def parse_array_spec(t):
    """解析数组类型写法：'T[N]' -> ('T', (N,))，'T[M,N]' 或 'T[M][N]' -> ('T', (M, N))；非数组返回 None。"""
    s = t.strip()
    if '[' not in s:
        return None
    m = re.fullmatch(r'([^\[]+)\[\s*(\d+)\s*\]', s)
    if m:
        n = int(m.group(2))
        if n <= 0:
            raise ValueError(f'数组长度必须为正整数: {t}')
        return m.group(1).strip(), (n,)
    m2 = re.fullmatch(r'([^\[]+)\[\s*(\d+)\s*,\s*(\d+)\s*\]', s) or re.fullmatch(r'([^\[]+)\[\s*(\d+)\s*\]\[\s*(\d+)\s*\]', s)
    if m2:
        d1, d2 = int(m2.group(2)), int(m2.group(3))
        if d1 <= 0 or d2 <= 0:
            raise ValueError(f'二维数组各维度必须为正整数: {t}')
        return m2.group(1).strip(), (d1, d2)
    raise ValueError(f'数组类型格式错误(支持 T[N] / T[M,N] / T[M][N]): {t}')


def parse_type_dims(t):
    """'BOOL' / 'INT[10]' / 'INT[3,4]' / 'INT[3][4]' -> (类型码, 元素类型码, 总个数, arr_2d_or_None)"""
    s = t.strip().upper()
    if '[' in s:
        base, dims = parse_array_spec(s)
        if base not in TYPE_NAMES:
            raise ValueError(f'不支持的数组类型: {t}')
        if len(dims) == 2:
            d1, d2 = dims
            return T_ARRAY, TYPE_NAMES[base], d1 * d2, (1, d1, d2)
        return T_ARRAY, TYPE_NAMES[base], dims[0], None
    if s not in TYPE_NAMES:
        raise ValueError(f'不支持的基础变量类型: {t}')
    return TYPE_NAMES[s], None, None, None


def parse_type(t):
    """'BOOL' / 'BYTE' / 'INT' / 'DINT' / 'REAL' / 'INT[10]' / 'INT[3,4]' -> (类型码, 元素类型码, 个数)"""
    code, elem, cnt, _a2d = parse_type_dims(t)
    return code, elem, cnt


class VarTable:
    """变量表构建器：自动分配地址（普通区 0x0210_0000 / 保持区 0x0200_0000，按类型对齐），也支持固定软元件地址。"""

    def __init__(self, template=None, start_bit=0x80, retain_start_bit=0):
        base = template or template_base()
        self.header = base['header']
        self.lvt = base['lvt']
        self.vars = []
        self.names = set()
        self.next_bit = start_bit
        self.next_retain_bit = retain_start_bit

    def _check_dup(self, name):
        if name.upper() in {n.upper() for n in self.names}:
            raise ValueError(f'变量重名: {name}')

    def add(self, name, typ, comment='', init=None, retain=False, addr=None):
        t_up = typ.strip().upper()
        if t_up in ('BYTE', 'IP', 'POINTER') or (t_up.startswith('STRING') and '[' not in t_up):
            return self.add_special(name, typ, comment=comment, init=init, retain=retain, addr=addr)
        code, elem, count, arr_2d = parse_type_dims(typ)
        self._check_dup(name)
        self.names.add(name)
        if code == T_ARRAY:
            bits = BITS[elem] * count
            align = 16 if BITS[elem] >= 16 else (8 if BITS[elem] == 8 else 1)
            if isinstance(init, (list, tuple)):
                flat = []
                for item in init:
                    if isinstance(item, (list, tuple)):
                        flat.extend(item)
                    else:
                        flat.append(item)
                val = '[' + ', '.join(_fmt_init(elem, x, for_array=True) for x in flat) + ']'
            elif isinstance(init, str) and init.strip().startswith('['):
                val = init.strip()
            else:
                val = f'[{count}({_fmt_init(elem, init, for_array=True)})]'
        else:
            bits, align = BITS[code], BITS[code]
            val = _fmt_init(code, init)
        if addr:
            m2 = addr_to_m2(addr)
            addr_b = _b(addr.strip().upper())
        elif retain:
            self.next_retain_bit = -(-self.next_retain_bit // align) * align
            m2 = RETAIN_BASE + self.next_retain_bit
            self.next_retain_bit += bits
            addr_b = b''
        else:
            self.next_bit = -(-self.next_bit // align) * align
            m2 = AUTO_BASE + self.next_bit
            self.next_bit += bits
            addr_b = b''
        v = {
            'a': code, 'b': code, 'name': _b(name), 'val': _b(val),
            'm1': 0x102 if retain else 0x101, 'm2': m2,
            'cm': _b(comment, allow_replace=True), 'addr': addr_b, 't1': 0, 't2': 0,
        }
        if code == T_ARRAY:
            v['arr'] = (0, T_ARRAY, elem, count)
            if arr_2d:
                v['arr_2d'] = arr_2d
        self.vars.append(v)
        return v

    def add_special(self, name, typ, comment='', init=None, retain=False, addr=None):
        """STRING<n> / BYTE 变量：默认 m2=0xFFFFFFFF 由 AutoShop 编译时分配，也支持 retain 与 addr。"""
        t = typ.strip().upper()
        self._check_dup(name)
        m2 = addr_to_m2(addr) if addr else UNALLOC
        addr_b = _b(addr.strip().upper()) if addr else b''
        m1 = 0x102 if retain else 0x101
        m = re.fullmatch(r'STRING(?:<(\d+)>|\((\d+)\))?', t)
        if m:
            n = int(m.group(1) or m.group(2) or 128)
            if not (1 <= n <= 255):
                raise ValueError(f'STRING 长度必须在 1..255: {typ}')
            v = {'a': T_STRING, 'b': T_STRING, 'name': _b(name), 'val': _b('' if init is None else str(init)),
                 'm1': m1, 'm2': m2, 'cm': _b(comment, allow_replace=True), 'addr': addr_b, 't1': 0, 't2': 0,
                 'stype': f'STRING<{n}>'.encode('ascii'), 'sx': 0x800}
        elif t in ('BYTE', 'IP', 'POINTER'):
            code = TYPE_NAMES[t]
            v = {'a': code, 'b': code, 'name': _b(name), 'val': _b(_fmt_init(code, init)),
                 'm1': m1, 'm2': m2, 'cm': _b(comment, allow_replace=True), 'addr': addr_b, 't1': 0, 't2': 0}
        else:
            raise ValueError(f'不支持的特殊类型: {typ}')
        self.names.add(name)
        self.vars.append(v)
        return v

    def add_struct(self, name, stype, comment='', retain=False, addr=None, bits=32):
        self._check_dup(name)
        self.names.add(name)
        align = 32
        alloc_bits = max(int(bits or 32), 32)
        if addr:
            m2 = addr_to_m2(addr)
            addr_b = _b(addr.strip().upper())
        elif retain:
            self.next_retain_bit = -(-self.next_retain_bit // align) * align
            m2 = RETAIN_BASE + self.next_retain_bit
            self.next_retain_bit += alloc_bits
            addr_b = b''
        else:
            self.next_bit = -(-self.next_bit // align) * align
            m2 = AUTO_BASE + self.next_bit
            self.next_bit += alloc_bits
            addr_b = b''
        v = {'a': T_STRUCT, 'b': T_STRUCT, 'name': _b(name), 'val': b'', 'm1': 0x102 if retain else 0x101,
             'm2': m2, 'cm': _b(comment, allow_replace=True), 'addr': addr_b, 't1': 0, 't2': 0, 'stype': _b(stype)}
        self.vars.append(v)
        return v

    def add_enum(self, name, etype, comment='', init=None, retain=False, addr=None):
        """ENUM 枚举变量(0x4000)：默认 m2=0xFFFFFFFF 由 AutoShop 编译分配，末尾附枚举类型名。"""
        self._check_dup(name)
        self.names.add(name)
        m2 = addr_to_m2(addr) if addr else UNALLOC
        addr_b = _b(addr.strip().upper()) if addr else b''
        val_b = _b('' if init is None else str(init))
        v = {'a': T_ENUM, 'b': T_ENUM, 'name': _b(name), 'val': val_b, 'm1': 0x102 if retain else 0x101,
             'm2': m2, 'cm': _b(comment, allow_replace=True), 'addr': addr_b, 't1': 0, 't2': 0, 'stype': _b(etype)}
        self.vars.append(v)
        return v

    def add_typed_array(self, name, elem_code, elem_stype, count, comment='', init=None, retain=False, addr=None, elem_bits=None, dims=None):
        """复杂元素一维/二维数组(STRUCT / ENUM / STRING<n> 数组)：STRUCT 数组必须分配真实 AUTO_BASE/RETAIN_BASE 地址。"""
        if elem_code not in _ARRAY_TYPED_ELEMS:
            raise ValueError(f'add_typed_array 仅用于 STRUCT/ENUM/STRING 元素，得到 {elem_code:#x}')
        arr_2d = None
        if dims is not None and len(dims) == 2:
            d1, d2 = int(dims[0]), int(dims[1])
            if d1 <= 0 or d2 <= 0:
                raise ValueError(f'二维数组维度必须为正整数: {dims}')
            count = d1 * d2
            arr_2d = (1, d1, d2)
        if not isinstance(count, int) or count <= 0:
            raise ValueError(f'数组长度必须为正整数: {count}')
        self._check_dup(name)
        self.names.add(name)
        if addr:
            m2 = addr_to_m2(addr)
            addr_b = _b(addr.strip().upper())
        elif elem_code == T_STRUCT or elem_bits:
            eb = int(elem_bits) if elem_bits else 32
            alloc_bits = max(eb * count, 32)
            align = 32
            if retain:
                self.next_retain_bit = -(-self.next_retain_bit // align) * align
                m2 = RETAIN_BASE + self.next_retain_bit
                self.next_retain_bit += alloc_bits
            else:
                self.next_bit = -(-self.next_bit // align) * align
                m2 = AUTO_BASE + self.next_bit
                self.next_bit += alloc_bits
            addr_b = b''
        else:
            m2 = UNALLOC
            addr_b = b''
        val_b = _b('' if init is None else str(init))
        v = {'a': T_ARRAY, 'b': T_ARRAY, 'name': _b(name), 'val': val_b, 'm1': 0x102 if retain else 0x101,
             'm2': m2, 'cm': _b(comment, allow_replace=True), 'addr': addr_b, 't1': 0, 't2': 0,
             'arr': (0, T_ARRAY, elem_code, count), 'stype': _b(elem_stype)}
        if arr_2d:
            v['arr_2d'] = arr_2d
        self.vars.append(v)
        return v

    def to_bytes(self):
        return dump({'header': self.header, 'lvt': self.lvt, 'vars': self.vars})


def template_base():
    import ld_template as T
    return {'header': L.read_header(L.Reader(T.GVT_HEADER)), 'lvt': copy.deepcopy(T.LVT)}


def used_end_bit(f, base=AUTO_BASE, struct_bits=None):
    """已有变量在指定自动区(普通区 AUTO_BASE / 保持区 RETAIN_BASE)占用到的最大位偏移。"""
    end = 0
    for v in f['vars']:
        if v['addr'] or not (base <= v['m2'] < base + AREA_SPAN):
            continue
        end = max(end, (v['m2'] - base) + var_bits(v, struct_bits))
    return end


def extend(f, start_bit=None, retain_start_bit=None, struct_bits=None):
    """基于已有变量表(parse 结果)继续追加变量，返回 VarTable。"""
    t = VarTable(
        template={'header': f['header'], 'lvt': f['lvt']},
        start_bit=used_end_bit(f, AUTO_BASE, struct_bits) if start_bit is None else start_bit,
        retain_start_bit=used_end_bit(f, RETAIN_BASE, struct_bits) if retain_start_bit is None else retain_start_bit,
    )
    t.vars = list(f['vars'])
    t.names = {v['name'].decode('gbk', 'replace') for v in f['vars']}
    return t
