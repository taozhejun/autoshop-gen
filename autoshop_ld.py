"""AutoShop .LD / .FB 梯形图文件读写（MFC CArchive 流）。

依据 Global.dll 反编译：
  CBaseData::Serialize   文件头(135 字节) + CLVTList
  CLDData::H530_Serialize 元素容器 + 连接 + 尾部表
  CLDElement::Serialize   元素本体
  CLDBlock/CLDFb/CLDFc    功能块 / 功能调用
  CLDConnector::Serialize 连接器

读：parse(bytes) -> dict；写：dump(dict) -> bytes。
所有字符串保持原始字节（GBK），保证逐字节往返。
"""
import struct

HDR_LEN = 135
_PRODUCT_MAGIC = b'AutoShop' + b'\x00' * 12
_GBK_FALLBACK = str.maketrans({
    '→': '->', '←': '<-', '↔': '<->',
    '≥': '>=', '≤': '<=', '≠': '!=',
    '×': '*', '÷': '/', '—': '-', '–': '-', '…': '...', '•': '*',
})


def gbk_bytes(s, allow_replace=False):
    """文本转 GBK 字节。注释/标题可传 allow_replace=True 避免特殊 Unicode 符号导致崩溃。"""
    if isinstance(s, bytes):
        return s
    try:
        return s.encode('gbk')
    except UnicodeEncodeError:
        if allow_replace:
            return s.translate(_GBK_FALLBACK).encode('gbk', 'replace')
        raise ValueError(f'标识符或文本包含 GBK 无法编码的字符: {s!r}') from None


class Reader:
    __slots__ = ('d', 'p', '_len')

    def __init__(self, data, pos=0):
        self.d = data
        self.p = pos
        self._len = len(data)

    def need(self, n):
        if n < 0:
            raise ValueError(f"读取长度不能为负 pos={self.p} need={n}")
        if self.p + n > self._len:
            raise EOFError(f"读越界 pos={self.p} need={n} len={self._len}")

    def u8(self):
        p = self.p
        if p >= self._len:
            raise EOFError(f"读越界 pos={p} need=1 len={self._len}")
        self.p = p + 1
        return self.d[p]

    def u16(self):
        p = self.p
        if p + 2 > self._len:
            raise EOFError(f"读越界 pos={p} need=2 len={self._len}")
        self.p = p + 2
        return struct.unpack_from('<H', self.d, p)[0]

    def u32(self):
        p = self.p
        if p + 4 > self._len:
            raise EOFError(f"读越界 pos={p} need=4 len={self._len}")
        self.p = p + 4
        return struct.unpack_from('<I', self.d, p)[0]

    def raw(self, n):
        p = self.p
        if n < 0:
            raise ValueError(f"读取长度不能为负 pos={p} need={n}")
        end = p + n
        if end > self._len:
            raise EOFError(f"读越界 pos={p} need={n} len={self._len}")
        self.p = end
        return self.d[p:end]

    def cstr(self):
        p = self.p
        d = self.d
        ln = self._len
        if p >= ln:
            raise EOFError(f"读越界 pos={p} need=1 len={ln}")
        n = d[p]
        p += 1
        if n == 0xFF:
            if p + 2 > ln:
                raise EOFError(f"读越界 pos={p} need=2 len={ln}")
            n = struct.unpack_from('<H', d, p)[0]
            p += 2
            if n == 0xFFFF:
                if p + 4 > ln:
                    raise EOFError(f"读越界 pos={p} need=4 len={ln}")
                n = struct.unpack_from('<I', d, p)[0]
                p += 4
        end = p + n
        if end > ln:
            raise EOFError(f"读越界 pos={p} need={n} len={ln}")
        self.p = end
        return d[p:end]

    def count(self):
        n = self.u16()
        if n == 0xFFFF:
            n = self.u32()
        return n

    def eof(self):
        return self.p >= self._len


class Writer:
    def __init__(self):
        self.b = bytearray()

    def u8(self, v):
        self.b.append(v & 0xFF)

    def u16(self, v):
        self.b += struct.pack('<H', v)

    def u32(self, v):
        self.b += struct.pack('<I', v)

    def raw(self, v):
        self.b += v

    def cstr(self, s):
        n = len(s)
        if n < 0xFF:
            self.u8(n)
        elif n < 0xFFFF:
            self.u8(0xFF)
            self.u16(n)
        else:
            self.u8(0xFF)
            self.u16(0xFFFF)
            self.u32(n)
        self.raw(s)

    def count(self, n):
        if n < 0xFFFF:
            self.u16(n)
        else:
            self.u16(0xFFFF)
            self.u32(n)

    def bytes(self):
        return bytes(self.b)


class ClassMap:
    """MFC CArchive 的类标签状态（整个文件共用一个流）。"""

    def __init__(self):
        self.names = []          # 已出现的类名，索引 = 类号-1

    # 读：返回类名，null 返回 None
    def read_tag(self, r):
        tag = r.u16()
        if tag == 0:
            return None
        if tag == 0xFFFF:
            schema = r.u16()
            n = r.u16()
            name = r.raw(n).decode('ascii')
            self.names.append((name, schema))
            return name
        if tag & 0x8000:
            return self.names[(tag & 0x7FFF) - 1][0]
        raise ValueError(f"对象索引标签 {tag:#x} 暂不支持")

    def write_tag(self, w, name, schema=1):
        for i, (n, _) in enumerate(self.names):
            if n == name:
                w.u16(0x8000 | (i + 1))
                return
        self.names.append((name, schema))
        w.u16(0xFFFF)
        w.u16(schema)
        w.u16(len(name))
        w.raw(name.encode('ascii'))


# ---------------------------------------------------------------- 文件头
def read_header(r):
    start = r.p
    h = {}
    h['product'] = r.raw(20)
    h['ver'] = r.raw(5)
    h['fsv'] = r.raw(5)
    h['pad'] = r.raw(95)
    h['a'] = r.u32()
    h['s1'] = r.cstr()
    h['b'] = r.u32()
    h['s2'] = r.cstr()
    if not h['s1'] and not h['s2'] and r.p - start != HDR_LEN:
        raise ValueError(f"文件头长度异常 {r.p - start}")
    return h


def write_header(w, h):
    w.raw(h['product'])
    w.raw(h['ver'])
    w.raw(h['fsv'])
    w.raw(h['pad'])
    w.u32(h['a'])
    w.cstr(h['s1'])
    w.u32(h['b'])
    w.cstr(h['s2'])


# ---------------------------------------------------------------- CLVTItem 列表
def read_lvt(r, cm):
    n = r.count()
    items = []
    for _ in range(n):
        name = cm.read_tag(r)
        assert name == 'CLVTItem', name
        it = {
            'f8': r.u32(), 'f12': r.u32(), 'f16': r.u32(),
            's20': r.cstr(), 's24': r.cstr(), 's4': r.cstr(),
        }
        items.append(it)
    return items


def write_lvt(w, cm, items):
    w.count(len(items))
    for it in items:
        cm.write_tag(w, 'CLVTItem')
        w.u32(it['f8'])
        w.u32(it['f12'])
        w.u32(it['f16'])
        w.cstr(it['s20'])
        w.cstr(it['s24'])
        w.cstr(it['s4'])


# ---------------------------------------------------------------- 元素
def read_element(r, etype):
    e = {'type': etype}
    e['ref'] = r.u16()              # CLDRefObject +20
    e['f8'] = r.u32()
    e['f4'] = r.u32()
    e['w60'] = r.u16()
    e['id'] = r.u32()               # +24
    e['f68'] = r.u32()
    e['f72'] = r.u32()
    e['f56'] = r.u32()
    e['f48'] = r.u32()
    e['f52'] = r.u32()
    e['w28'] = r.u16()
    e['text'] = r.cstr()            # +36
    e['f32'] = r.u32()              # +32 类型
    e['w30'] = r.u16()
    n = r.count()
    e['plist'] = []
    for _ in range(n):
        e['plist'].append({
            's4': r.cstr(), 'f12': r.u32(), 'f24': r.u32(),
            's8': r.cstr(), 'f20': r.u32(),
        })
    if etype in (14, 15, 16):
        e['blk'] = read_block_part(r, etype)
    return e


def write_element(w, e):
    w.u16(e['ref'])
    w.u32(e['f8'])
    w.u32(e['f4'])
    w.u16(e['w60'])
    w.u32(e['id'])
    w.u32(e['f68'])
    w.u32(e['f72'])
    w.u32(e['f56'])
    w.u32(e['f48'])
    w.u32(e['f52'])
    w.u16(e['w28'])
    w.cstr(e['text'])
    w.u32(e['f32'])
    w.u16(e['w30'])
    w.count(len(e['plist']))
    for p in e['plist']:
        w.cstr(p['s4'])
        w.u32(p['f12'])
        w.u32(p['f24'])
        w.cstr(p['s8'])
        w.u32(p['f20'])
    if e['type'] in (14, 15, 16):
        write_block_part(w, e['type'], e['blk'])


def read_block_part(r, etype):
    b = {}
    b['ver'] = r.cstr()             # "0.01"
    b['name'] = r.cstr()            # +260 / +264
    if etype == 15:
        b['inst'] = r.cstr()        # CLDFb +352
    b['w80'] = r.u16()
    b['w82'] = r.u16()
    n = r.count()
    b['params'] = [r.cstr() for _ in range(n)]
    return b


def write_block_part(w, etype, b):
    w.cstr(b['ver'])
    w.cstr(b['name'])
    if etype == 15:
        w.cstr(b['inst'])
    w.u16(b['w80'])
    w.u16(b['w82'])
    w.count(len(b['params']))
    for s in b['params']:
        w.cstr(s)


# ---------------------------------------------------------------- 连接器
def read_conn(r):
    c = {}
    c['ref'] = r.u16()
    c['f24'] = r.u32()
    n = r.u32()
    c['a'] = [r.u32() for _ in range(n)]
    m = r.u32()
    c['b'] = [r.u32() for _ in range(m)]
    return c


def write_conn(w, c):
    w.u16(c['ref'])
    w.u32(c['f24'])
    w.u32(len(c['a']))
    for v in c['a']:
        w.u32(v)
    w.u32(len(c['b']))
    for v in c['b']:
        w.u32(v)


# ---------------------------------------------------------------- 梯形图段 (CLDData)
def read_ladder(r, cm):
    s = {}
    s['header'] = read_header(r)
    s['lvt'] = read_lvt(r, cm)
    n = r.count()
    s['elements'] = []
    for _ in range(n):
        key = r.u32()
        etype = r.u32()
        e = read_element(r, etype)
        e['key'] = key
        s['elements'].append(e)
    nc = r.count()
    s['conns'] = [read_conn(r) for _ in range(nc)]
    s['t256'] = r.u32()
    s['t252'] = r.u32()
    s['t244'] = r.u32()
    n1 = r.u32()
    s['arr1'] = [r.u16() for _ in range(n1)]
    n2 = r.u32()
    s['arr2'] = [r.u16() for _ in range(n2)]
    n3 = r.u32()
    s['tail'] = [(r.u32(), r.u32()) for _ in range(n3)]
    return s


def write_ladder(w, cm, s):
    write_header(w, s['header'])
    write_lvt(w, cm, s['lvt'])
    w.count(len(s['elements']))
    for e in s['elements']:
        w.u32(e['key'])
        w.u32(e['type'])
        write_element(w, e)
    w.count(len(s['conns']))
    for c in s['conns']:
        write_conn(w, c)
    w.u32(s['t256'])
    w.u32(s['t252'])
    w.u32(s['t244'])
    w.u32(len(s['arr1']))
    for v in s['arr1']:
        w.u16(v)
    w.u32(len(s['arr2']))
    for v in s['arr2']:
        w.u16(v)
    w.u32(len(s['tail']))
    for a, b in s['tail']:
        w.u32(a)
        w.u32(b)


# ---------------------------------------------------------------- FB 接口段
# 一行变量：type串, kind(数据类型码 1=BOOL 4=INT 16 32 128=数组…), name, comment, init,
#           usage(0 局部 1 输入 2 输出), c, d, e
def read_iface(r, end):
    i = {'name': r.cstr(), 'pre': r.raw(4)}
    n = r.u32()
    i['rows'] = []
    for _ in range(n):
        i['rows'].append({
            'type': r.cstr(), 'kind': r.u32(), 'name': r.cstr(),
            'comment': r.cstr(), 'init': r.cstr(),
            'usage': r.u32(), 'c': r.u32(), 'd': r.u32(), 'e': r.u32(),
        })
    i['post'] = r.raw(end - r.p)
    return i


def write_iface(w, i):
    w.cstr(i['name'])
    w.raw(i['pre'])
    w.u32(len(i['rows']))
    for x in i['rows']:
        w.cstr(x['type'])
        w.u32(x['kind'])
        w.cstr(x['name'])
        w.cstr(x['comment'])
        w.cstr(x['init'])
        w.u32(x['usage'])
        w.u32(x['c'])
        w.u32(x['d'])
        w.u32(x['e'])
    w.raw(i['post'])


# FC 接口行比 FB 少 init 和 c 两项：type串, kind, name, comment, usage(0 局部 1 输入 2 输出 3 输入输出), d(=0xFFFFFFFF), e(=0)
# 接口段 pre = 00 02 00 00(FB 是 00 01 00 00)；FC 文件没有 FB 那 4 字节尾
def read_iface_fc(r, end):
    i = {'name': r.cstr(), 'pre': r.raw(4)}
    n = r.u32()
    i['rows'] = []
    for _ in range(n):
        i['rows'].append({'type': r.cstr(), 'kind': r.u32(), 'name': r.cstr(), 'comment': r.cstr(),
                          'usage': r.u32(), 'd': r.u32(), 'e': r.u32()})
    i['post'] = r.raw(end - r.p)
    return i


def write_iface_fc(w, i):
    w.cstr(i['name'])
    w.raw(i['pre'])
    w.u32(len(i['rows']))
    for x in i['rows']:
        w.cstr(x['type'])
        w.u32(x['kind'])
        w.cstr(x['name'])
        w.cstr(x['comment'])
        w.u32(x['usage'])
        w.u32(x['d'])
        w.u32(x['e'])
    w.raw(i['post'])


# ---------------------------------------------------------------- 文件
def _find_second_header(data):
    """查找 FB/FC 文件里第二段(梯形图段)的 20 字节产品魔数起始位置；找不到返回 -1。"""
    return data.find(_PRODUCT_MAGIC, HDR_LEN)


def parse(data, kind=None):
    """解析 .LD / .FB / .FC。kind 传 'LD'/'FB'/'FC'（或扩展名）显式指定；
    缺省按内容自动识别（含第二段产品头则按接口段 pre 字节区分 FB=00010000 / FC=00020000）。"""
    cm = ClassMap()
    r = Reader(data)
    f = {}
    second = _find_second_header(data)
    if kind is not None:
        kind = kind.upper().lstrip('.')
        if kind in ('FB', 'FC') and second <= 0:
            raise ValueError(f'{kind} 文件缺少第二个 AutoShop 头')
        if kind == 'LD':
            second = -1
    if second > 0:
        # FB / FC：先是接口段（头 + LVT + 接口数据），再是梯形图段
        f['iface_header'] = read_header(r)
        f['iface_lvt'] = read_lvt(r, cm)
        if kind is None:
            saved = r.p
            r.cstr()
            pre = r.raw(4)
            r.p = saved
            detected = 'FC' if pre == b'\x00\x02\x00\x00' else 'FB'
        else:
            detected = kind
        f['kind'] = detected
        f['iface'] = (read_iface_fc if detected == 'FC' else read_iface)(r, second)
        body_ver = data[second + 20:second + 25]
        if body_ver.startswith(b'2.'):
            f['body_kind'] = 'ST'
            short = body_ver.rstrip(b'\x00') == b'2.0'
            st_hdr = r.raw(125) if short else read_header(r)
            st_lvt = read_lvt(r, cm)
            st_code = r.cstr()
            st_tail = r.raw(4) if (len(data) - r.p) >= 4 else r.raw(len(data) - r.p)
            f['st'] = {'header': st_hdr, 'short_header': short, 'lvt': st_lvt, 'code': st_code, 'tail': st_tail}
            if not r.eof():
                f['trailer'] = r.raw(len(data) - r.p)
            return f
        f['body_kind'] = 'LD'
    else:
        f['kind'] = 'LD'
        f['body_kind'] = 'LD'
    f['ladder'] = read_ladder(r, cm)
    if not r.eof():
        f['trailer'] = r.raw(len(data) - r.p)
    return f


def dump(f):
    cm = ClassMap()
    w = Writer()
    if f['kind'] in ('FB', 'FC'):
        write_header(w, f['iface_header'])
        write_lvt(w, cm, f['iface_lvt'])
        (write_iface_fc if f['kind'] == 'FC' else write_iface)(w, f['iface'])
    if f.get('body_kind') == 'ST' or 'st' in f:
        st = f['st']
        if st.get('short_header'):
            w.raw(st['header'])
        else:
            write_header(w, st['header'])
        write_lvt(w, cm, st['lvt'])
        w.cstr(st['code'])
        w.raw(st.get('tail', b'\x00\x00\x00\x00'))
        if 'trailer' in f:
            w.raw(f['trailer'])
    else:
        write_ladder(w, cm, f['ladder'])
        if 'trailer' in f:
            w.raw(f['trailer'])
    return w.bytes()
