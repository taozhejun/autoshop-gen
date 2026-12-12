"""AutoShop 元件监控表 (MAIN.mon / H530QUICKMONTABLE.qmt) 读写器。

二进制格式经 global.dll (CH530ElemMonItem::Serialize @ 0x1005cef0, PutIntoBuffer @ 0x1005c4f0)
逆向核实，支持逐字节无损往返：
  - 0x0000..0x00ce (207B): CBaseData 头 (ver=2.0, fsv=2.4, 含 4 个 CLVTItem, 占用 MFC PID 1..5)
  - 0x00cf (2B, uint16 LE; >=0xffff 用扩展计数): CObArray 条目数 N
  - N 条 CH530ElemMonItem (wSchema=1, 首次写 ff ff 01 00 10 00 "CH530ElemMonItem" 分配 PID=6，后续写 06 80):
      1. CString:  tag          ("H530ElemMonItem")
      2. uint32:   check_result (+0x0c, 默认 0)
      3. uint32:   data_type    (+0x14, EnumGCMDataType, 默认 0)
      4. uint32:   row_no       (+0x28, 行号)
      5. uint32:   display_type (+0x34, 0=十进制, 1=十六进制, 2=二进制, 3=浮点/字符)
      6. uint32:   row_level    (+0x2c, 折叠层级, 默认 0)
      7. uint32:   row_collapse (+0x30, 折叠状态, 默认 0)
      8. HString:  elem_name    (+0x20, 变量名/符号名)
      9. HString:  address      (+0x08, 软元件地址或变量名)
     10. HString:  type_str     (+0x10, 类型字符串如 BOOL/INT/DINT/REAL)
     11. HString:  cur_value    (+0x18, 当前值占位, 默认 "")
     12. HString:  comment      (+0x24, 注释)
"""
import struct

MON_HEADER_LEN = 207
MON_CLASS_NAME = b'CH530ElemMonItem'
MON_ITEM_TAG = 'H530ElemMonItem'
MON_CLASS_PID = 6

DISPLAY_MAP = {'DEC': 0, 'HEX': 1, 'BIN': 2, 'FLOAT': 3, 'STR': 3}
TYPE_CODE_MAP = {
    '': 0, 'BOOL': 1, 'BYTE': 2, 'INT': 3, 'DINT': 4, 'REAL': 5, 'STRING': 6,
}


def _read_cstr(data, pos):
    n = data[pos]
    pos += 1
    if n == 0xff:
        (n,) = struct.unpack_from('<H', data, pos)
        pos += 2
        if n == 0xffff:
            (n,) = struct.unpack_from('<I', data, pos)
            pos += 4
    return data[pos:pos + n].decode('gbk', 'replace'), pos + n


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


def _norm_display(val):
    if isinstance(val, int):
        return val
    u = str(val).strip().upper()
    if u in DISPLAY_MAP:
        return DISPLAY_MAP[u]
    raise ValueError(f'监控显示格式无效: {val!r} (支持 {sorted(DISPLAY_MAP)} 或 0..3)')


class MonTable:
    """MAIN.mon / H530QUICKMONTABLE.qmt 元件监控表。"""

    def __init__(self, header, items=None):
        self.header = bytes(header)
        self.items = list(items or [])

    @classmethod
    def parse(cls, data):
        if len(data) < MON_HEADER_LEN + 2 or not data.startswith(b'AutoShop'):
            raise ValueError(f'不是有效的监控表 .mon/.qmt (len={len(data)})')
        header = data[:MON_HEADER_LEN]
        cnt, pos = _read_count(data, MON_HEADER_LEN)
        items = []
        for _ in range(cnt):
            (tag,) = struct.unpack_from('<H', data, pos)
            pos += 2
            if tag == 0xffff:
                _schema, clen = struct.unpack_from('<HH', data, pos)
                pos += 4
                cname = data[pos:pos + clen]
                pos += clen
                if cname != MON_CLASS_NAME:
                    raise ValueError(f'监控表意外类名: {cname!r}')
            elif (tag & 0x8000) == 0:
                raise ValueError(f'监控表非法对象标签: 0x{tag:04x}')
            item_tag, pos = _read_cstr(data, pos)
            chk, dt, rno, disp, rlvl, rcol = struct.unpack_from('<6I', data, pos)
            pos += 24
            elem_name, pos = _read_cstr(data, pos)
            address, pos = _read_cstr(data, pos)
            type_str, pos = _read_cstr(data, pos)
            cur_val, pos = _read_cstr(data, pos)
            comment, pos = _read_cstr(data, pos)
            items.append({
                'tag': item_tag,
                'check_result': chk,
                'data_type': dt,
                'row_no': rno,
                'display_type': disp,
                'row_level': rlvl,
                'row_collapse': rcol,
                'name': elem_name,
                'address': address,
                'type': type_str,
                'cur_value': cur_val,
                'comment': comment,
            })
        if pos != len(data):
            raise ValueError(f'监控表尾部有多余字节: {len(data) - pos}')
        return cls(header, items)

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            return cls.parse(f.read())

    def set_entries(self, entries, min_rows=5):
        """用给定监控项列表覆盖监控表（不足 min_rows 行时补空行，与 AutoShop 默认一致）。"""
        rows = []
        for idx, e in enumerate(entries):
            if isinstance(e, str):
                e = {'name': e, 'address': e}
            name = e.get('name', e.get('address', ''))
            addr = e.get('address', name)
            tstr = str(e.get('type', '')).upper()
            dt = int(e.get('data_type', TYPE_CODE_MAP.get(tstr, 0)))
            disp = _norm_display(e.get('display', e.get('display_type', 0)))
            rows.append({
                'tag': MON_ITEM_TAG,
                'check_result': 0,
                'data_type': dt,
                'row_no': idx,
                'display_type': disp,
                'row_level': 0,
                'row_collapse': 0,
                'name': name,
                'address': addr,
                'type': tstr,
                'cur_value': '',
                'comment': e.get('comment', ''),
            })
        while len(rows) < min_rows:
            rows.append({
                'tag': MON_ITEM_TAG,
                'check_result': 0, 'data_type': 0, 'row_no': 0,
                'display_type': 0, 'row_level': 0, 'row_collapse': 0,
                'name': '', 'address': '', 'type': '', 'cur_value': '', 'comment': '',
            })
        self.items = rows
        return self

    def active_items(self):
        return [
            {k: it[k] for k in ('name', 'address', 'type', 'display_type', 'comment') if it.get(k) or k == 'display_type'}
            for it in self.items if it.get('name') or it.get('address')
        ]

    def dump(self):
        out = bytearray(self.header)
        out += _write_count(len(self.items))
        for i, it in enumerate(self.items):
            if i == 0:
                out += b'\xff\xff' + struct.pack('<HH', 1, len(MON_CLASS_NAME)) + MON_CLASS_NAME
            else:
                out += struct.pack('<H', 0x8000 | MON_CLASS_PID)
            out += _write_cstr(it.get('tag', MON_ITEM_TAG))
            out += struct.pack(
                '<6I',
                int(it.get('check_result', 0)),
                int(it.get('data_type', 0)),
                int(it.get('row_no', 0)),
                int(it.get('display_type', 0)),
                int(it.get('row_level', 0)),
                int(it.get('row_collapse', 0)),
            )
            out += _write_cstr(it.get('name', ''))
            out += _write_cstr(it.get('address', ''))
            out += _write_cstr(it.get('type', ''))
            out += _write_cstr(it.get('cur_value', ''))
            out += _write_cstr(it.get('comment', ''))
        return bytes(out)

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self.dump())
