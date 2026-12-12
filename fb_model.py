"""AutoShop 功能块(.FB)与梯形图子程序(.LD)整文件构建器。

FB 文件 = 接口段(头 ver 5.02 + CLVT + 名字 + 变量行) + 梯形图段(头 ver 5.01 + CLVT + ...) + 4 字节尾(全 0)。
接口行 (type, kind, name, comment, init, usage, c, d, e)：
  kind  1=BOOL 4=INT 16=DINT 32=REAL（新版 type 串为空；数组 kind=128, type='INT[20]'）
  usage 0=局部 1=输入 2=输出
  c=1, d=0xFFFFFFFF, e=0（AutoShop 4.10 新建的行；FB_loca 里个别旧行 d=0 / c=2,e=1，含义未明）
"""
import copy
import re

import autoshop_ld as L
import ld_model as M
import ld_template as T

KIND = {'BOOL': 1, 'BYTE': 0x2000, 'INT': 4, 'DINT': 16, 'REAL': 32, 'POINTER': 0x400, 'IP': 0x1000}
INIT = {'BOOL': 'OFF', 'BYTE': '0', 'INT': '0', 'DINT': '0', 'REAL': '0.000000', 'POINTER': '0', 'IP': '192.168.1.0'}
USAGE = {'local': 0, 'input': 1, 'output': 2, 'inout': 3}
T_STRING, T_STRUCT, T_ARRAY, T_ENUM, T_FB = 0x800, 0x40, 128, 0x4000, 0x100


def _b(s, allow_replace=False):
    return L.gbk_bytes(s, allow_replace=allow_replace)


def _fmt_init(vtype, init):
    if isinstance(init, bool):
        return ('ON' if init else 'OFF') if vtype == 'BOOL' else ('1' if init else '0')
    if vtype == 'REAL' and isinstance(init, (int, float)):
        return f'{float(init):.6f}'
    return str(init)


class Var:
    """FB/FC 接口变量：支持 BOOL/BYTE/INT/DINT/REAL/IP/POINTER、一维数组(含基础/结构体/枚举/STRING)、STRING<n>、结构体与枚举。"""

    def __init__(self, name, vtype='BOOL', usage='input', init=None, comment='', struct_names=None, enum_names=None, fb_names=None):
        raw_t = vtype.strip()
        up_t = raw_t.upper()
        self.arr = None                                  # 数组：'INT[20]' -> ('INT', 20)
        self.str_len = None                              # STRING<n>
        self.struct_type = None                          # 自定义结构体名
        self.enum_type = None                            # 自定义枚举名
        self.fb_type = None                              # 嵌套功能块名 (0x100)
        sm = re.fullmatch(r'STRING(?:<(\d+)>|\((\d+)\))?', up_t)
        if '[' in up_t:
            m1 = re.fullmatch(r'([^\[]+)\[\s*(\d+)\s*\]', raw_t)
            m2 = re.fullmatch(r'([^\[]+)\[\s*(\d+)\s*,\s*(\d+)\s*\]', raw_t) or re.fullmatch(r'([^\[]+)\[\s*(\d+)\s*\]\[\s*(\d+)\s*\]', raw_t)
            if m1:
                base_raw = m1.group(1).strip()
                dims = (int(m1.group(2)),)
            elif m2:
                base_raw = m2.group(1).strip()
                dims = (int(m2.group(2)), int(m2.group(3)))
            else:
                raise ValueError(f'数组类型写法如 INT[20] 或 INT[3,4]，得到 {vtype}')
            if any(d <= 0 for d in dims):
                raise ValueError(f'数组各维度必须为正整数，得到 {vtype}')
            base_up = base_raw.upper()
            cnt = dims[0] if len(dims) == 1 else dims[0] * dims[1]
            bsm = re.fullmatch(r'STRING(?:<(\d+)>|\((\d+)\))?', base_up)
            if base_up in KIND:
                canon_base = base_up
            elif bsm:
                sn = int(bsm.group(1) or bsm.group(2) or 128)
                if not (1 <= sn <= 255):
                    raise ValueError(f'STRING 长度必须在 1..255，得到 {vtype}')
                canon_base = f'STRING<{sn}>'
            elif struct_names and base_up in {s.upper() for s in struct_names}:
                canon_base = next(s for s in struct_names if s.upper() == base_up)
            elif enum_names and base_up in {e.upper() for e in enum_names}:
                canon_base = next(e for e in enum_names if e.upper() == base_up)
            else:
                raise ValueError(f'数组类型写法如 INT[20] 或 INT[3,4]，得到 {vtype}')
            dim_s = ','.join(str(d) for d in dims)
            self.arr = (canon_base, cnt)
            self.dims = dims
            self.vtype = f'{canon_base}[{dim_s}]'
            self.kind = T_ARRAY
            self.type_str = _b(self.vtype)
            default_init = b''
        elif sm:
            n = int(sm.group(1) or sm.group(2) or 128)
            if not (1 <= n <= 255):
                raise ValueError(f'STRING 长度必须在 1..255，得到 {vtype}')
            self.str_len = n
            self.vtype = f'STRING<{n}>'
            self.kind = T_STRING
            self.type_str = self.vtype.encode('ascii')
            default_init = b''
        elif up_t in KIND:
            self.vtype = up_t
            self.kind = KIND[up_t]
            self.type_str = b''
            default_init = INIT[up_t]
        elif enum_names and up_t in {e.upper() for e in enum_names}:
            canon = next(e for e in enum_names if e.upper() == up_t)
            self.enum_type = canon
            self.vtype = canon
            self.kind = T_ENUM
            self.type_str = _b(canon)
            default_init = b''
        elif struct_names and up_t in {s.upper() for s in struct_names}:
            canon = next(s for s in struct_names if s.upper() == up_t)
            self.struct_type = canon
            self.vtype = canon
            self.kind = T_STRUCT
            self.type_str = _b(canon)
            default_init = b''
        elif fb_names and up_t in {f.upper() for f in fb_names}:
            canon = next(f for f in fb_names if f.upper() == up_t)
            self.fb_type = canon
            self.vtype = canon
            self.kind = T_FB
            self.type_str = _b(canon)
            default_init = b''
        else:
            raise ValueError(f'暂只支持 {sorted(KIND)} / STRING<n> / 类型[个数] / 已定义结构体 / 已定义枚举 / 已定义功能块，得到 {vtype}')
        if usage not in USAGE:
            raise ValueError(f'接口变量 usage 必须为 {sorted(USAGE)}，得到 {usage!r}')
        self.name, self.usage, self.comment = name, usage, comment
        self.init = default_init if init is None else _fmt_init(self.vtype, init)

    def row(self):
        return {'type': self.type_str, 'kind': self.kind, 'name': _b(self.name),
                'comment': _b(self.comment, allow_replace=True),
                'init': _b(self.init), 'usage': USAGE[self.usage], 'c': 1, 'd': 0xFFFFFFFF, 'e': 0}


def fc_row(v):
    """FC 接口行：比 FB 少 init、c 两项。usage 0 局部 1 输入 2 输出 3 输入输出；新建行 d=0xFFFFFFFF, e=0。"""
    r = v.row()
    return {'type': r['type'], 'kind': r['kind'], 'name': r['name'], 'comment': r['comment'],
            'usage': r['usage'], 'd': 0xFFFFFFFF, 'e': 0}


def _header(ver):
    h = L.read_header(L.Reader(T.HEADER))
    h['ver'] = ver
    return h


def build_ld(networks, pad_to=15):
    """子程序 .LD 字节。networks: [ld_model.Network]。"""
    lad = M.build(M.template_base(), networks, pad_to=pad_to)
    return L.dump({'kind': 'LD', 'ladder': lad}), lad


def build_fb(name, variables, networks, pad_to=15, trailer=b'\x00\x00\x00\x00'):
    """功能块 .FB 字节。variables: [Var]；networks: [ld_model.Network]。"""
    lad = M.build(M.template_base(), networks, pad_to=pad_to, is_fb=True)
    f = {
        'kind': 'FB',
        'iface_header': _header(b'5.02\x00'),
        'iface_lvt': copy.deepcopy(T.LVT),
        'iface': {'name': _b(name), 'pre': bytes.fromhex('00010000'), 'rows': [v.row() for v in variables],
                  'post': b'\x00\x00\x00\x00'},
        'ladder': lad,
        'trailer': trailer,
    }
    return L.dump(f), lad


def build_fc(name, variables, networks, pad_to=15):
    """函数 .FC 字节：结构同 FB(接口段 + 梯形图段)，接口行用 FC 布局、接口段 pre=00020000、没有 4 字节尾。"""
    lad = M.build(M.template_base(), networks, pad_to=pad_to, is_fb=True)
    f = {
        'kind': 'FC',
        'iface_header': _header(b'5.02\x00'),
        'iface_lvt': copy.deepcopy(T.LVT),
        'iface': {'name': _b(name), 'pre': bytes.fromhex('00020000'), 'rows': [fc_row(v) for v in variables],
                  'post': b'\x00\x00\x00\x00'},
        'ladder': lad,
    }
    return L.dump(f), lad


def _st_section(code, eol='\r\n'):
    if isinstance(code, str):
        code = code.replace('\r\n', '\n').replace('\r', '\n')
        if eol != '\n':
            code = code.replace('\n', eol)
    return {
        'header': _header(b'2.4\x00\x00'),
        'short_header': False,
        'lvt': copy.deepcopy(T.LVT),
        'code': _b(code, allow_replace=True),
        'tail': b'\x00\x00\x00\x00',
    }


def build_st_fb(name, variables, code, eol='\r\n', trailer=b'\x00\x00\x00\x00'):
    """ST 语言功能块 .FB 字节：接口段(ver 5.02) + CSTData ST 段(ver 2.4) + 4 字节 FB 尾(CH530FBType::Serialize)，清单登记 FileType=81, ProgType=7。"""
    f = {
        'kind': 'FB',
        'body_kind': 'ST',
        'iface_header': _header(b'5.02\x00'),
        'iface_lvt': copy.deepcopy(T.LVT),
        'iface': {'name': _b(name), 'pre': bytes.fromhex('00010000'), 'rows': [v.row() for v in variables],
                  'post': b'\x00\x00\x00\x00'},
        'st': _st_section(code, eol),
        'trailer': trailer,
    }
    return L.dump(f)


def build_st_fc(name, variables, code, eol='\r\n'):
    """ST 语言函数 .FC 字节：接口段(ver 5.02, pre=00020000) + CSTData ST 段(ver 2.4)，清单登记 FileType=82, ProgType=8。"""
    f = {
        'kind': 'FC',
        'body_kind': 'ST',
        'iface_header': _header(b'5.02\x00'),
        'iface_lvt': copy.deepcopy(T.LVT),
        'iface': {'name': _b(name), 'pre': bytes.fromhex('00020000'), 'rows': [fc_row(v) for v in variables],
                  'post': b'\x00\x00\x00\x00'},
        'st': _st_section(code, eol),
    }
    return L.dump(f)


def fb_pins(variables):
    """按接口顺序取出 FB 的引脚：([输入名], [输出名])。局部变量不是引脚。"""
    return ([v.name for v in variables if v.usage in ('input', 'inout')],      # in-out 排在输入侧，按接口顺序
            [v.name for v in variables if v.usage == 'output'])
