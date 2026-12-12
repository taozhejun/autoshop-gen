"""枚举定义文件 (.enum)：用户自定义的枚举类型(DUT)。

布局(实查 H530SysResMgr.dll CH530EnumTypeData_HC / CH530EnumType_HC / CEnumMember_HC)：
  217 字节 = CBaseData 头(135 字节, 版本 5.03) + CLVT 表(82 字节)
  CString 枚举名, u32 0x4000, u32 成员数
  每个成员(CEnumMember_HC::Serialize @ 0x1000d860):
    CString 成员名(+0x28), CString 注释(+0x34, GBK), CString 枚举值(+0x38, 十进制整数串如 '0')
清单登记(AutoShop.exe 0x00420812 开关表 idx_table[86]=53 -> 86+3=89 确认):
  FileType 89, ProgType 3, POUID -1, 文件名 <名>.enum；不进 folder.txt。
枚举变量在变量表里:
  a=b=0x4000, 值串为初值成员名(缺省取首成员), m1=0x101/0x102, m2=0xFFFFFFFF(或固定地址),
  记录末尾多一个 CString 枚举类型名。
"""
import copy

import autoshop_ld as L
import ld_template as T

ENUM_CODE = 0x4000
ENUM_VER = b'5.03\x00'
_INT32_MIN, _INT32_MAX = -2147483648, 2147483647


def _normalize_members(members):
    """规范化成员列表为 [(成员名, int值, 注释)]。
    支持元素写法：
      - (name, val, comment) / (name, val) / (name,)
      - {'name': ..., 'value': ..., 'comment': ...}
      - 'MEMBER_NAME' (自动从 0 或上一项 +1 递增)
    """
    if not members:
        raise ValueError('枚举定义至少需要一个成员')
    out = []
    seen_names = set()
    seen_vals = set()
    next_val = 0
    for item in members:
        if isinstance(item, str):
            mn, val, cm = item, None, ''
        elif isinstance(item, dict):
            mn = item['name']
            val = item.get('value')
            cm = item.get('comment', '')
        else:
            mn = item[0]
            val = item[1] if len(item) > 1 else None
            cm = item[2] if len(item) > 2 else ''
        mn = str(mn).strip()
        if not mn:
            raise ValueError('枚举成员名不能为空')
        if mn.upper() in seen_names:
            raise ValueError(f'枚举成员名重复: {mn}')
        seen_names.add(mn.upper())
        if val is None or val == '':
            ival = next_val
        else:
            try:
                ival = int(val)
            except (TypeError, ValueError) as e:
                raise ValueError(f'枚举成员 {mn} 的值必须是整数，得到 {val!r}') from e
        if not (_INT32_MIN <= ival <= _INT32_MAX):
            raise ValueError(f'枚举成员 {mn} 的值超出 32 位有符号整数范围: {ival}')
        if ival in seen_vals:
            raise ValueError(f'枚举成员 {mn} 的值 {ival} 与其他成员重复')
        seen_vals.add(ival)
        next_val = ival + 1
        out.append((mn, ival, '' if cm is None else str(cm)))
    return out


def build(name, members):
    """构建 .enum 文件字节。members: [(成员名, 值, 注释)] 或 dict/str 列表。"""
    norm = _normalize_members(members)
    w = L.Writer()
    cm = L.ClassMap()
    h = L.read_header(L.Reader(T.HEADER))
    h['ver'] = ENUM_VER
    L.write_header(w, h)
    L.write_lvt(w, cm, copy.deepcopy(T.LVT))
    w.cstr(L.gbk_bytes(name))
    w.u32(ENUM_CODE)
    w.u32(len(norm))
    for mn, ival, cm_txt in norm:
        w.cstr(L.gbk_bytes(mn))
        w.cstr(L.gbk_bytes(cm_txt, allow_replace=True))
        w.cstr(str(ival).encode('ascii'))
    return w.bytes()


def parse(data):
    """解析 .enum 文件，返回 (name_bytes, code, [(mn_bytes, val_bytes, cm_bytes), ...])。
    注意：磁盘顺序为 (name, comment, val_str)，返回元组统一为 (name, val, comment)。"""
    r = L.Reader(data)
    cm = L.ClassMap()
    L.read_header(r)
    L.read_lvt(r, cm)
    name = r.cstr()
    code = r.u32()
    n = r.u32()
    rows = []
    for _ in range(n):
        mn = r.cstr()
        cm_txt = r.cstr()
        val = r.cstr()
        rows.append((mn, val, cm_txt))
    if not r.eof():
        raise ValueError(f'.enum 尾部有 {len(data) - r.p} 字节未解析')
    return name, code, rows
