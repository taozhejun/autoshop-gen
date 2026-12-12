"""AutoShop 软元件符号/注释表 (VarList.gdt) 读写器。

二进制格式经 global.dll (CGVTTable_HC::Serialize @ 0x10036d50, CGVTItem::Serialize @ 0x10036580)
逆向核实，支持逐字节无损往返：
  - 0x0000..0x00ce (207B): CBaseData 头 (ver=2.0, fsv=2.4, 含 4 个 CLVTItem, 占用 MFC PID 1..5)
  - 0x00cf (2B, uint16 LE; 若 >= 0xffff 则 0xffff + uint32 LE): CObArray 条目数 N
  - N 条 CGVTItem (CRuntimeClass wSchema=1, 首次写 ff ff 01 00 08 00 "CGVTItem" 分配 PID=6，后续写 06 80):
      1. HString (MFC CString GBK): name         (软元件符号/别名，可空)
      2. HString (MFC CString GBK): address      (软元件地址，如 X0 / Y0 / M10 / D100)
      3. HString (MFC CString GBK): comment      (软元件注释)
      4. uint32 LE:                 check_result (0 = 正常)
"""
import struct

GDT_HEADER_LEN = 207
GDT_CLASS_NAME = b'CGVTItem'
GDT_CLASS_PID = 6  # CLVTItem(1) + 4 CLVTItem instances(2..5) -> CGVTItem class = 6


def _read_cstr(data, pos):
    if pos >= len(data):
        raise ValueError('VarList.gdt 读取字符串越界')
    n = data[pos]
    pos += 1
    if n == 0xff:
        (n,) = struct.unpack_from('<H', data, pos)
        pos += 2
        if n == 0xffff:
            (n,) = struct.unpack_from('<I', data, pos)
            pos += 4
    s = data[pos:pos + n]
    return s.decode('gbk', 'replace'), pos + n


def _write_cstr(text):
    b = (text or '').encode('gbk', 'replace')
    n = len(b)
    if n < 0xff:
        return bytes([n]) + b
    if n < 0xffff:
        return b'\xff' + struct.pack('<H', n) + b
    return b'\xff\xff\xff' + struct.pack('<I', n) + b


def _read_count(data, pos):
    (n,) = struct.unpack_from('<H', data, pos)
    pos += 2
    if n == 0xffff:
        (n,) = struct.unpack_from('<I', data, pos)
        pos += 4
    return n, pos


def _write_count(n):
    if n < 0xffff:
        return struct.pack('<H', n)
    return b'\xff\xff' + struct.pack('<I', n)


class GdtTable:
    """VarList.gdt 软元件注释表。"""

    def __init__(self, header, items=None):
        self.header = bytes(header)
        # items: list of {'address': str, 'name': str, 'comment': str, 'check_result': int}
        self.items = list(items or [])

    @classmethod
    def parse(cls, data):
        if len(data) < GDT_HEADER_LEN + 2 or not data.startswith(b'AutoShop'):
            raise ValueError(f'不是有效的 VarList.gdt (len={len(data)})')
        header = data[:GDT_HEADER_LEN]
        cnt, pos = _read_count(data, GDT_HEADER_LEN)
        items = []
        for i in range(cnt):
            (tag,) = struct.unpack_from('<H', data, pos)
            pos += 2
            if tag == 0xffff:
                _schema, clen = struct.unpack_from('<HH', data, pos)
                pos += 4
                cname = data[pos:pos + clen]
                pos += clen
                if cname != GDT_CLASS_NAME:
                    raise ValueError(f'VarList.gdt 意外的类名: {cname!r}')
            elif (tag & 0x8000) == 0:
                raise ValueError(f'VarList.gdt 非法对象标签: 0x{tag:04x} @ {pos - 2}')
            name, pos = _read_cstr(data, pos)
            addr, pos = _read_cstr(data, pos)
            comment, pos = _read_cstr(data, pos)
            (chk,) = struct.unpack_from('<I', data, pos)
            pos += 4
            items.append({
                'address': addr,
                'name': name,
                'comment': comment,
                'check_result': chk,
            })
        if pos != len(data):
            raise ValueError(f'VarList.gdt 尾部有多余字节: {len(data) - pos}')
        return cls(header, items)

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            return cls.parse(f.read())

    def set(self, address, comment='', name=''):
        addr = address.strip().upper()
        if not addr:
            raise ValueError('软元件地址不能为空')
        for it in self.items:
            if it['address'].upper() == addr:
                it['comment'] = comment
                if name:
                    it['name'] = name
                return it
        it = {'address': addr, 'name': name or '', 'comment': comment or '', 'check_result': 0}
        self.items.append(it)
        return it

    def dump(self):
        out = bytearray(self.header)
        out += _write_count(len(self.items))
        for i, it in enumerate(self.items):
            if i == 0:
                out += b'\xff\xff' + struct.pack('<HH', 1, len(GDT_CLASS_NAME)) + GDT_CLASS_NAME
            else:
                out += struct.pack('<H', 0x8000 | GDT_CLASS_PID)
            out += _write_cstr(it.get('name', ''))
            out += _write_cstr(it.get('address', ''))
            out += _write_cstr(it.get('comment', ''))
            out += struct.pack('<I', int(it.get('check_result', 0)))
        return bytes(out)

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self.dump())
