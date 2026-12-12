"""AutoShop 工程目录读写：把各个生成器串起来。

    p = Project.clone('生成/测试工程', '生成/测试工程2')     # 先复制一份(原工程永远不动)
    p.add_var('GEN2_CNT', 'INT', '计数')                    # 全局变量   -> 变量表.gvt
    p.add_fb('FB_StartStop', [Var(...)], [Network(...)])    # 功能块     -> .FB + 清单 + folder.txt + config.ini
    p.add_instance('FB_SS1', 'FB_StartStop')                # 功能块实例 -> 功能块实例.fbi (地址与变量共用一个分配器)
    p.add_ld_sub('SBR_生成测试', [Network(...)])             # 梯形图子程序 -> .LD + 清单 + folder.txt
    p.add_st_sub('SBR_GenST', 'x := 1;\n...')               # ST 子程序  -> .ST + 清单 + folder.txt
    p.save()                                                # 先做操作数检查，通过才落盘

落盘的文件：新增的 POU 文件、*.hcp(加密清单)、folder.txt、config.ini、功能块实例.fbi、变量表.gvt。
不改的(AutoShop 下次保存/编译时自己重新生成)：<工程名>.hcpp 工程包、Compile/Temp 编译产物、*.dat 步表。
"""
import glob
import os
import re
import shutil
import struct
import zlib

import autoshop_ld as L
import enum_file
import fb_model
import fbi_tool as F
import gdt_file as GDT
import hcp_tool
import mon_file as MON
import sys_config as SC
import stru_file
import ld_model as M
import ld_vars as V
import st_file

GVT, FBI = '变量表.gvt', '功能块实例.fbi'
FB_HEIGHT = 155                          # config.ini [FB_LVT_Heigth] 里新建 FB 的默认值
_ECAT_AXIS_TAG = b'\x28\x01\x00\x80'     # EtherCat.dat 中轴名 TLV 标签(0x80000128 + u32 len + ASCII/GBK 名)


def _gbk(s, allow_replace=False):
    return L.gbk_bytes(s, allow_replace=allow_replace)


def _align(n, a):
    return -(-n // a) * a


# ------------------------------------------------------------------ folder.txt
class FolderTxt:
    """folder.txt (GBK, CRLF)：PROG / FB / FC 三段，每段 'ROOT' 之后支持嵌套缩进的
    '\\t+FOLDER\\t<目录名>' 与 '\\t+FILE\\t<文件名>'。兼容无分组与多级分组。"""

    def __init__(self, text):
        self.lines = text.split('\r\n')

    def text(self):
        return '\r\n'.join(self.lines)

    def _section_bounds(self, section):
        i = self.lines.index(section)
        j = i + 2                           # 'ROOT' 在 i+1
        k = j
        while k < len(self.lines) and self.lines[k].startswith('\t'):
            k += 1
        return j, k

    def files(self, section):
        j, k = self._section_bounds(section)
        out = []
        for line in self.lines[j:k]:
            s = line.lstrip('\t')
            if s.startswith('FILE\t'):
                out.append(s[5:])
        return out

    def _find_folder_range(self, start, end, depth, name):
        """在 [start, end) 的第 depth 层查找 FOLDER <name>，返回 (子块起始行, 子块结束行) 或 None。"""
        prefix = '\t' * depth + 'FOLDER\t'
        i = start
        while i < end:
            line = self.lines[i]
            tabs = len(line) - len(line.lstrip('\t'))
            if tabs == depth and line.startswith(prefix) and line[len(prefix):].upper() == name.upper():
                c_end = i + 1
                while c_end < end and (len(self.lines[c_end]) - len(self.lines[c_end].lstrip('\t'))) > depth:
                    c_end += 1
                return i + 1, c_end
            i += 1
        return None

    def _insert_file_in_range(self, start, end, depth, filename):
        prefix = '\t' * depth + 'FILE\t'
        key = lambda n: _gbk(n).upper()
        pos = end
        i = start
        while i < end:
            line = self.lines[i]
            tabs = len(line) - len(line.lstrip('\t'))
            if tabs == depth and line.startswith(prefix):
                cur = line[len(prefix):]
                if cur != 'MAIN.LD' and key(cur) > key(filename):
                    pos = i
                    break
            elif tabs == depth and line.startswith('\t' * depth + 'FOLDER\t'):
                # 根/同级文件插在文件夹块之前(按文件排序时)
                if pos == end:
                    pos = i
                break
            i += 1
        self.lines.insert(pos, prefix + filename)

    def add(self, section, filename, folder=None):
        if any(f.upper() == filename.upper() for f in self.files(section)):
            raise ValueError(f'folder.txt 已有 {filename}')
        start, end = self._section_bounds(section)
        if not folder:
            self._insert_file_in_range(start, end, 1, filename)
            return
        parts = [p.strip() for p in re.split(r'[/\\]+', str(folder)) if p.strip()]
        depth = 1
        for part in parts:
            rng = self._find_folder_range(start, end, depth, part)
            if rng is None:
                self.lines.insert(end, '\t' * depth + 'FOLDER\t' + part)
                start, end = end + 1, end + 1
            else:
                start, end = rng
            depth += 1
        self._insert_file_in_range(start, end, depth, filename)

    def remove(self, section, filename):
        j, k = self._section_bounds(section)
        target = filename.upper()
        for idx in range(j, k):
            s = self.lines[idx].lstrip('\t')
            if s.startswith('FILE\t') and s[5:].upper() == target:
                self.lines.pop(idx)
                return True
        return False


def _config_add_fb_height(text, fileid, height=FB_HEIGHT, section='[FB_LVT_Heigth]'):
    """config.ini 的 [FB_LVT_Heigth](FC 是 [FUNC_LVT_Heigth])段加一行 '<文件id>=155'(按 id 升序)。"""
    lines = text.split('\r\n')
    if section not in lines:      # AutoShop 新建的空工程还没有这一段
        while lines and not lines[-1]:
            lines.pop()
        lines += [section, '']
    i = lines.index(section)
    j = i + 1
    while j < len(lines) and lines[j] and not lines[j].startswith('['):
        j += 1
    pos = j
    for k in range(i + 1, j):
        key = int(lines[k].split('=')[0])
        if key == fileid:
            return text
        if key > fileid:
            pos = k
            break
    lines.insert(pos, f'{fileid}={height}')
    return '\r\n'.join(lines)


# ------------------------------------------------------------------ 操作数检查
_RAW = re.compile(
    r"^(?:"
    r"[XY][0-7]+(?:[ZV]\d+)?|"
    r"[MDSTCRBWLF]\d+(?:\.\d+)?(?:[ZV]\d+)?|"
    r"(?:SM|SD|HD|HM|HS|HT|HC|SW|SB)\d+(?:\.\d+)?(?:[ZV]\d+)?|"
    r"[ZV]\d+|"
    r"K[1-8](?:[XY][0-7]+|[MSB]\d+|(?:HM|HS|SM)\d+)|"
    r"K-?\d+|"
    r"H[0-9A-Fa-f]+|"
    r"E-?\d+(?:\.\d+)?(?:E[+-]?\d+)?|"
    r"-?\d+(?:\.\d+)?(?:E[+-]?\d+)?|"
    r"TRUE|FALSE|ON|OFF|"
    r"'[^']*'|\"[^\"]*\"|"
    r"-"
    r")$",
    re.I,
)
_MNEMONIC_FIRST = (M.INST, M.CMP)
_TOKEN_SPLIT = re.compile(r"'[^']*'|\"[^\"]*\"|\S+")


def _split_tokens(text):
    return _TOKEN_SPLIT.findall(text)


def operand_tokens(lad):
    """梯形图段里每个元素用到的操作数记号：[(元素id, 类型, 记号, 是否实例名)]。"""
    out = []
    for e in lad['elements']:
        t = e['type']
        if t in (M.V, M.H, M.NET, M.INV, M.MEP, M.MEF):
            continue
        toks = _split_tokens(e['text'].decode('gbk', 'replace'))
        skip = 0
        if t == M.FB:
            skip = 3                            # CALL_FB <FB名> <实例名>
            if len(toks) >= 3:
                out.append((e['id'], t, toks[2], True))
        elif t == M.FC:
            skip = 2                            # CALL_FC <FC名>
        elif t == M.BLK or t in _MNEMONIC_FIRST or (t == M.OUT and len(toks) > 1):
            skip = 1                            # 助记符 / 功能块名
        for tok in toks[skip:]:
            out.append((e['id'], t, tok, False))
    return out


# ------------------------------------------------------------------ FCInstTbl.fci 解析与写回
def parse_fci(data):
    """解析 FCInstTbl.fci：返回 (head_bytes, entries)，每条为 dict(pre8, inst, mid5, base, z10, fc, ff4)。"""
    r = L.Reader(data)
    cm = L.ClassMap()
    L.read_header(r)
    L.read_lvt(r, cm)
    head = data[:r.p]
    cnt = r.u32()
    entries = []
    for _ in range(cnt):
        entries.append({
            'pre8': r.raw(8), 'inst': r.cstr(), 'mid5': r.raw(5),
            'base': r.u32(), 'z10': r.raw(10), 'fc': r.cstr(), 'ff4': r.raw(4),
        })
    tail = data[r.p:]
    return head, entries, tail


def dump_fci(head, entries, tail=b''):
    w = L.Writer()
    w.raw(head)
    w.u32(len(entries))
    for e in entries:
        w.raw(e['pre8'])
        w.cstr(e['inst'])
        w.raw(e['mid5'])
        w.u32(e['base'])
        w.raw(e['z10'])
        w.cstr(e['fc'])
        w.raw(e['ff4'])
    w.raw(tail)
    return w.bytes()


def make_fci_entry(name, base=V.UNALLOC):
    n = _gbk(name)
    inst = b'_FC_' + n.upper()
    return {
        'pre8': bytes.fromhex('0002000000020000'), 'inst': inst,
        'mid5': bytes.fromhex('0001000000'), 'base': base,
        'z10': b'\x00' * 10, 'fc': n, 'ff4': b'\xff' * 4,
    }


def extract_ecat_axes(data):
    """从 EtherCat.dat 中按 TLV 标签 0x80000128 提取精确的轴名列表。"""
    axes = []
    pos = 0
    while True:
        i = data.find(_ECAT_AXIS_TAG, pos)
        if i < 0 or i + 8 > len(data):
            break
        ln = struct.unpack_from('<I', data, i + 4)[0]
        if 1 <= ln <= 128 and i + 8 + ln <= len(data):
            raw = data[i + 8:i + 8 + ln]
            try:
                name = raw.decode('gbk')
                if name and all(ord(ch) >= 32 for ch in name):
                    axes.append(name)
            except UnicodeDecodeError:
                pass
        pos = i + 8 + (ln if ln <= 128 else 0)
    return axes


# ------------------------------------------------------------------ 工程
class Project:
    def __init__(self, root, _manifest=None, _hcp_path=None):
        self.root = os.path.abspath(root)
        src = None
        if _manifest is not None and _hcp_path is not None:
            self.hcp_path = _hcp_path
        else:
            hcps = glob.glob(os.path.join(self.root, '*.hcp'))
            if len(hcps) != 1:
                baks = glob.glob(os.path.join(self.root, '*.hcpBAK'))
                if not hcps and len(baks) == 1:
                    hcps, src = [baks[0][:-3]], baks[0]      # 只有备份：读备份，save 时存成 .hcp(打开时不写任何文件)
                else:
                    raise FileNotFoundError(f'{self.root} 里应该恰有一个 *.hcp，实际 {hcps}')
            self.hcp_path = hcps[0]
        self._pending = {}                       # 文件名 -> 字节(save 时写)
        self._removed = set()                    # save 时需要删除的旧文件(例如 MAIN.LD 切为 MAIN.ST)
        self._lads = {}                          # 文件名 -> (梯形图段, 额外可见的名字)
        self._fb_rows = {}                       # FB/FC 名大写 -> 接口行
        self._struct_parse_cache = {}            # 文件名 -> (raw_bytes, sname_up, parsed_rows)
        self._struct_bits_cache = None           # (sig, bits_dict)
        self._dirty = {'hcp': False, 'folder': False, 'config': False, 'fbi': False, 'gvt': False}
        self.log = []
        self._ecat_cache = None
        self.man = _manifest if _manifest is not None else hcp_tool.Manifest.load(src or self.hcp_path)
        self.folder = FolderTxt(self._read_text('folder.txt'))
        self.config = self._read_text('config.ini')
        self.fbi = F.InstTable.parse(self._read('功能块实例.fbi'))
        self.gvt = V.parse(self._read(GVT))
        sbits = self.struct_bits_map()
        self.vt = V.extend(self.gvt, struct_bits=sbits)
        self._inst_end = self._compute_auto_end(sbits)
        self.vt.next_bit = max(self.vt.next_bit, self._inst_end)

    # ---- 复制
    @classmethod
    def clone(cls, src, dst):
        if os.path.exists(dst):
            raise FileExistsError(f'{dst} 已存在，不覆盖')
        shutil.copytree(src, dst)
        return cls(dst)

    # ---- 读
    def _p(self, name):
        return os.path.join(self.root, name)

    def _read(self, name):
        if name in self._pending:
            return self._pending[name]
        with open(self._p(name), 'rb') as f:
            return f.read()

    def _exists(self, name):
        if name in self._removed:
            return False
        return name in self._pending or os.path.exists(self._p(name))

    def _read_text(self, name):
        return self._read(name).decode('gbk')

    def struct_defs(self):
        """工程内所有结构体定义(含 _pending)：{结构体名大写: [(成员名, 类型串, 类型码, 注释), ...]}。"""
        out = {}
        cache = self._struct_parse_cache
        for e in self.man.entries():
            if e['FileType'] != '31':
                continue
            fn = e['FileName']
            if not self._exists(fn):
                continue
            try:
                raw = self._pending.get(fn)
                cached = cache.get(fn)
                if raw is not None:
                    if cached is not None and cached[0] is raw:
                        out[cached[1]] = cached[2]
                        continue
                else:
                    raw = self._read(fn)
                    if cached is not None and cached[0] == raw:
                        out[cached[1]] = cached[2]
                        continue
                sname, _code, rows = stru_file.parse(raw)
                sname_up = sname.decode('gbk', 'replace').upper()
                parsed = [
                    (mn.decode('gbk', 'replace'), ts.decode('gbk', 'replace'), c, cm.decode('gbk', 'replace'))
                    for mn, ts, c, cm in rows
                ]
                cache[fn] = (raw, sname_up, parsed)
                out[sname_up] = parsed
            except Exception:
                pass
        return out

    def struct_bits_map(self):
        """各结构体在自动分配区占用的位数估算：{结构体名大写: bits}（多轮迭代以支持嵌套结构体任意顺序）。"""
        sig = tuple((e['FileName'], id(self._pending.get(e['FileName'])))
                    for e in self.man.entries() if e['FileType'] == '31')
        if self._struct_bits_cache is not None and self._struct_bits_cache[0] == sig:
            return dict(self._struct_bits_cache[1])
        defs = self.struct_defs()
        bits = {}
        for _ in range(max(1, len(defs))):
            changed = False
            for name, rows in defs.items():
                nb = stru_file.struct_bits(rows, bits)
                if bits.get(name) != nb:
                    bits[name] = nb
                    changed = True
            if not changed:
                break
        self._struct_bits_cache = (sig, dict(bits))
        return bits

    def enum_names(self):
        """工程内所有枚举类型名(大写集合)。"""
        return {e['Caption'].upper() for e in self.man.entries() if e['FileType'] == '89'}

    def enum_defs(self):
        """工程内所有枚举定义(含 _pending)：{枚举名大写: [(成员名, int值, 注释), ...]}。"""
        out = {}
        for e in self.man.entries():
            if e['FileType'] != '89':
                continue
            fn = e['FileName']
            if not self._exists(fn):
                continue
            try:
                ename, _code, rows = enum_file.parse(self._read(fn))
                out[ename.decode('gbk', 'replace').upper()] = [
                    (mn.decode('gbk', 'replace'), int(val.decode('ascii', 'replace')), cm.decode('gbk', 'replace'))
                    for mn, val, cm in rows
                ]
            except Exception:
                pass
        return out

    def fb_rows(self, fb):
        """FB/FC 的接口行(先看本次新建/登记的，再读磁盘上的 .FB/.FC)；找不到返回 None。"""
        fb = fb if isinstance(fb, str) else fb.decode('gbk')
        key = fb.upper()
        if key in self._fb_rows:
            return self._fb_rows[key]
        for ext in ('.FB', '.FC'):
            fn = fb + ext
            if self._exists(fn):
                rows = L.parse(self._read(fn), ext[1:])['iface']['rows']
                self._fb_rows[key] = rows
                return rows
        return None

    def _inst_end_bit(self, x, sbits=None):
        if not (F.AUTO_BASE <= x.base < F.AUTO_BASE + F.AREA_SPAN):
            return 0
        rows = self.fb_rows(x.fb)
        bits = F.bits_upper_bound(rows, sbits) if rows is not None else 1024
        return (x.base - F.AUTO_BASE) + bits

    def _compute_auto_end(self, sbits=None):
        """扫描功能块实例、SYS_ETHERCAT.ecgvt、SYS_EIP.eIPgvt、FCInstTbl.fci 在 AUTO_BASE 占用的最大末位。"""
        end = max([self._inst_end_bit(x, sbits) for x in self.fbi.records] + [0])
        for gfn in ('SYS_ETHERCAT.ecgvt', 'SYS_EIP.eIPgvt'):
            if self._exists(gfn):
                try:
                    end = max(end, V.used_end_bit(V.parse(self._read(gfn)), V.AUTO_BASE, sbits))
                except Exception:
                    pass
        if self._exists('FCInstTbl.fci'):
            try:
                _h, fci_ents, _t = parse_fci(self._read('FCInstTbl.fci'))
                for fe in fci_ents:
                    if V.AUTO_BASE <= fe['base'] < V.AUTO_BASE + V.AREA_SPAN:
                        rows = self.fb_rows(fe['fc'])
                        bits = F.bits_upper_bound(rows, sbits) if rows is not None else 256
                        end = max(end, (fe['base'] - V.AUTO_BASE) + bits)
            except Exception:
                pass
        return end

    # ---- 名字
    def names(self):
        """变量表里的变量名 + 实例名 + ECAT/EIP 系统变量名(大写，AutoShop 对标识符不区分大小写)。"""
        s = {v['name'].decode('gbk', 'replace').upper() for v in self.vt.vars}
        s |= {x.name.decode('gbk', 'replace').upper() for x in self.fbi.records}
        s |= set(self.ecat_vars())
        return s

    def sub_names(self):
        return {e['Caption'].upper() for e in self.man.entries() if e['ProgType'] == '1'}

    # ---- 登记
    def _register(self, kind, name, ext, section, folder=None):
        fn = name + ext
        fid = self.man.add_file(kind, name, ext)
        self.folder.add(section, fn, folder=folder)
        self._dirty['hcp'] = self._dirty['folder'] = True
        return fid, fn

    def _check_new_name(self, name, ext):
        if (self.man.find(name + ext) is not None) or self._exists(name + ext):
            raise ValueError(f'{name + ext} 已存在')

    def add_ld_sub(self, name, networks, pad_to=15, folder=None):
        self._check_new_name(name, '.LD')
        data, lad = fb_model.build_ld(networks, pad_to)
        self._must_validate(name, lad)
        fid, fn = self._register(hcp_tool.LD_SUB, name, '.LD', 'PROG', folder=folder)
        self._pending[fn] = data
        self._lads[fn] = (lad, set())
        self.log.append(f'梯形图子程序 {fn}  id={fid}  {len(data)}字节')
        return lad

    def add_int_sub(self, name, networks, pad_to=1, folder=None):
        """中断子程序(INT_xxx.LD)：文件格式和普通 LD 子程序相同，只是清单里 ProgType=2、POUID=-1、计数 MaxIntID。
        触发源(外部/定时/比较中断)在 AutoShop 的中断配置里指定，这里只生成程序体。"""
        self._check_new_name(name, '.LD')
        data, lad = fb_model.build_ld(networks, pad_to)
        self._must_validate(name, lad)
        fid, fn = self._register(hcp_tool.INT_SUB, name, '.LD', 'PROG', folder=folder)
        self._pending[fn] = data
        self._lads[fn] = (lad, set())
        self.log.append(f'中断子程序 {fn}  id={fid}  {len(data)}字节')
        return lad

    def replace_ld_sub(self, name, networks, pad_to=15):
        """用生成的内容整个换掉一个已登记的梯形图子程序(例如重新生成 MAIN 调用的 SBR_测试，让它再 CALL 新子程序)。"""
        fn = name if name.upper().endswith('.LD') else name + '.LD'
        if self.man.find(fn) is None or not self._exists(fn):
            raise FileNotFoundError(f'{fn} 不在清单里或文件不存在，不能替换')
        data, lad = fb_model.build_ld(networks, pad_to)
        self._must_validate(name, lad)
        self._pending[fn] = data
        self._lads[fn] = (lad, set())
        self.log.append(f'替换梯形图子程序 {fn}  {len(data)}字节')
        return lad

    def replace_st_sub(self, name, code, eol='\r\n'):
        """替换已登记的 ST 子程序源码。"""
        fn = name if name.upper().endswith('.ST') else name + '.ST'
        if self.man.find(fn) is None or not self._exists(fn):
            raise FileNotFoundError(f'{fn} 不在清单里或文件不存在，不能替换')
        data = st_file.build_st(code, eol)
        self._pending[fn] = data
        self.log.append(f'替换 ST 子程序 {fn}  {len(data)}字节')

    def replace_main_st(self, code, eol='\r\n'):
        """将主程序切换/替换为 ST 语言 MAIN.ST (FileType=80, ProgType=0, POUID=0)。"""
        data = st_file.build_st(code, eol)
        ent_ld = self.man.find('MAIN.LD')
        ent_st = self.man.find('MAIN.ST')
        if ent_ld is not None:
            pat = r'(<file id="' + str(ent_ld['id']) + r'">)(.*?)(</file>)'
            def _swap(m):
                body = m.group(2)
                body = re.sub(r'<FileType>\d+</FileType>', '<FileType>80</FileType>', body, count=1)
                body = re.sub(r'<FileName>[^<]+</FileName>', '<FileName>MAIN.ST</FileName>', body, count=1)
                return m.group(1) + body + m.group(3)
            self.man.text, _ = re.subn(pat, _swap, self.man.text, count=1, flags=re.S)
            self.folder.lines = [
                ln.replace('\tFILE\tMAIN.LD', '\tFILE\tMAIN.ST') if '\tFILE\tMAIN.LD' in ln else ln
                for ln in self.folder.lines
            ]
            self._dirty['hcp'] = self._dirty['folder'] = True
            self._pending.pop('MAIN.LD', None)
            self._lads.pop('MAIN.LD', None)
            self._removed.add('MAIN.LD')
        elif ent_st is None:
            raise FileNotFoundError('清单中找不到 MAIN.LD 或 MAIN.ST')
        self._removed.discard('MAIN.ST')
        self._pending['MAIN.ST'] = data
        self.log.append(f'替换 ST 主程序 MAIN.ST  {len(data)}字节')

    def append_ld(self, name, networks):
        """在已有梯形图(MAIN.LD、子程序、或 .FB/.FC)末尾追加网络，原有网络一字不动。"""
        fn = name if name.upper().endswith(('.LD', '.FB', '.FC')) else name + '.LD'
        if self.man.find(fn) is None:
            raise FileNotFoundError(f'{fn} 不在清单里，不能追加')
        ext = fn.rsplit('.', 1)[1].upper()
        is_fb = ext in ('FB', 'FC')
        f = L.parse(self._read(fn), ext)
        if f.get('body_kind') == 'ST':
            raise ValueError(f'{fn} 是 ST 语言功能块/函数，不支持追加梯形图网络')
        extra = self._lads[fn][1] if fn in self._lads else (
            {r['name'].decode('gbk', 'replace').upper() for r in f['iface']['rows']} if is_fb else set()
        )
        if fn in self._lads:
            f['ladder'] = self._lads[fn][0]
        lad = M.append(f['ladder'], networks, is_fb=is_fb)
        self._must_validate(fn, lad)
        f['ladder'] = lad
        data = L.dump(f)
        self._pending[fn] = data
        self._lads[fn] = (lad, extra)
        self.log.append(f'追加 {len(networks)} 个网络到 {fn}  -> {len(data)}字节')
        return lad

    def add_st_sub(self, name, code, eol='\r\n', folder=None):
        self._check_new_name(name, '.ST')
        data = st_file.build_st(code, eol)
        fid, fn = self._register(hcp_tool.ST_SUB, name, '.ST', 'PROG', folder=folder)
        self._pending[fn] = data
        self.log.append(f'ST 子程序 {fn}  id={fid}  {len(data)}字节')

    def add_st_int(self, name, code, eol='\r\n', folder=None):
        """ST 中断子程序：FileType=80, ProgType=2, folder.txt PROG 段。"""
        self._check_new_name(name, '.ST')
        data = st_file.build_st(code, eol)
        fid, fn = self._register(hcp_tool.ST_INT, name, '.ST', 'PROG', folder=folder)
        self._pending[fn] = data
        self.log.append(f'ST 中断子程序 {fn}  id={fid}  {len(data)}字节')

    def add_fb(self, name, variables, networks, pad_to=15, folder=None):
        self._check_new_name(name, '.FB')
        data, lad = fb_model.build_fb(name, variables, networks, pad_to)
        self._must_validate(name, lad)
        fid, fn = self._register(hcp_tool.FB, name, '.FB', 'FB', folder=folder)
        self.config = _config_add_fb_height(self.config, fid)
        self._dirty['config'] = True
        self._pending[fn] = data
        self._lads[fn] = (lad, {v.name.upper() for v in variables})     # FB 内部可直接用自己的接口变量
        self._fb_rows[name.upper()] = [v.row() for v in variables]
        self.log.append(f'功能块 {fn}  id={fid}  {len(data)}字节  接口 {[v.name for v in variables]}')
        return lad

    def replace_fb(self, name, variables, networks, pad_to=15):
        """替换已有功能块 .FB 的接口与程序体。"""
        fn = name if name.upper().endswith('.FB') else name + '.FB'
        base = fn[:-3]
        if self.man.find(fn) is None:
            raise FileNotFoundError(f'{fn} 不在清单里，不能替换')
        data, lad = fb_model.build_fb(base, variables, networks, pad_to)
        self._must_validate(base, lad)
        self._pending[fn] = data
        self._lads[fn] = (lad, {v.name.upper() for v in variables})
        self._fb_rows[base.upper()] = [v.row() for v in variables]
        self.log.append(f'替换功能块 {fn}  {len(data)}字节')
        return lad

    def add_st_fb(self, name, variables, code, eol='\r\n', folder=None):
        """ST 语言功能块：.FB + 清单(81/7) + folder.txt FB 段 + config.ini [FB_LVT_Heigth]。"""
        self._check_new_name(name, '.FB')
        data = fb_model.build_st_fb(name, variables, code, eol)
        fid, fn = self._register(hcp_tool.ST_FB, name, '.FB', 'FB', folder=folder)
        self.config = _config_add_fb_height(self.config, fid)
        self._dirty['config'] = True
        self._pending[fn] = data
        self._fb_rows[name.upper()] = [v.row() for v in variables]
        self.log.append(f'ST 功能块 {fn}  id={fid}  {len(data)}字节  接口 {[v.name for v in variables]}')

    def replace_st_fb(self, name, variables, code, eol='\r\n'):
        """替换已有 ST 功能块 .FB 的接口与源码。"""
        fn = name if name.upper().endswith('.FB') else name + '.FB'
        base = fn[:-3]
        if self.man.find(fn) is None:
            raise FileNotFoundError(f'{fn} 不在清单里，不能替换')
        data = fb_model.build_st_fb(base, variables, code, eol)
        self._pending[fn] = data
        self._lads.pop(fn, None)
        self._fb_rows[base.upper()] = [v.row() for v in variables]
        self.log.append(f'替换 ST 功能块 {fn}  {len(data)}字节')

    def _fci_add(self, name):
        head, entries, tail = parse_fci(self._read('FCInstTbl.fci'))
        if not any(e['fc'].decode('gbk', 'replace').upper() == name.upper() for e in entries):
            rows = self.fb_rows(name)
            sbits = self.struct_bits_map()
            bits = F.bits_upper_bound(rows, sbits) if rows is not None else 256
            base = _align(max(self.vt.next_bit, self._inst_end), 32)
            entries.append(make_fci_entry(name, base=F.AUTO_BASE + base))
            self._inst_end = base + bits
        self._pending['FCInstTbl.fci'] = dump_fci(head, entries, tail)

    def add_fc(self, name, variables, networks, pad_to=15, folder=None):
        """函数 FC：.FC + 清单(46/8) + folder.txt FC 段 + config.ini [FUNC_LVT_Heigth] + FCInstTbl.fci 里一条。"""
        self._check_new_name(name, '.FC')
        data, lad = fb_model.build_fc(name, variables, networks, pad_to)
        self._must_validate(name, lad)
        fid, fn = self._register(hcp_tool.FC, name, '.FC', 'FC', folder=folder)
        self.config = _config_add_fb_height(self.config, fid, section='[FUNC_LVT_Heigth]')
        self._dirty['config'] = True
        self._pending[fn] = data
        self._lads[fn] = (lad, {v.name.upper() for v in variables})
        self._fb_rows[name.upper()] = [fb_model.fc_row(v) for v in variables]
        self._fci_add(name)
        self.log.append(f'函数 {fn}  id={fid}  {len(data)}字节  接口 {[v.name for v in variables]}')
        return lad

    def replace_fc(self, name, variables, networks, pad_to=15):
        """替换已有函数 .FC 的接口与程序体。"""
        fn = name if name.upper().endswith('.FC') else name + '.FC'
        base = fn[:-3]
        if self.man.find(fn) is None:
            raise FileNotFoundError(f'{fn} 不在清单里，不能替换')
        data, lad = fb_model.build_fc(base, variables, networks, pad_to)
        self._must_validate(base, lad)
        self._pending[fn] = data
        self._lads[fn] = (lad, {v.name.upper() for v in variables})
        self._fb_rows[base.upper()] = [fb_model.fc_row(v) for v in variables]
        self.log.append(f'替换函数 {fn}  {len(data)}字节')
        return lad

    def add_st_fc(self, name, variables, code, eol='\r\n', folder=None):
        """ST 语言函数：.FC + 清单(82/8) + folder.txt FC 段 + config.ini [FUNC_LVT_Heigth] + FCInstTbl.fci。"""
        self._check_new_name(name, '.FC')
        data = fb_model.build_st_fc(name, variables, code, eol)
        fid, fn = self._register(hcp_tool.ST_FC, name, '.FC', 'FC', folder=folder)
        self.config = _config_add_fb_height(self.config, fid, section='[FUNC_LVT_Heigth]')
        self._dirty['config'] = True
        self._pending[fn] = data
        self._fb_rows[name.upper()] = [fb_model.fc_row(v) for v in variables]
        self._fci_add(name)
        self.log.append(f'ST 函数 {fn}  id={fid}  {len(data)}字节  接口 {[v.name for v in variables]}')

    def replace_st_fc(self, name, variables, code, eol='\r\n'):
        """替换已有 ST 函数 .FC 的接口与源码。"""
        fn = name if name.upper().endswith('.FC') else name + '.FC'
        base = fn[:-3]
        if self.man.find(fn) is None:
            raise FileNotFoundError(f'{fn} 不在清单里，不能替换')
        data = fb_model.build_st_fc(base, variables, code, eol)
        self._pending[fn] = data
        self._lads.pop(fn, None)
        self._fb_rows[base.upper()] = [fb_model.fc_row(v) for v in variables]
        self.log.append(f'替换 ST 函数 {fn}  {len(data)}字节')

    def import_fb(self, path, folder=None):
        """把别的工程里现成的 .FB 文件原样拿进来(字节不改，只登记清单/文件夹/config)。返回接口行。"""
        name, ext = os.path.splitext(os.path.basename(path))
        if ext.upper() != '.FB':
            raise ValueError(f'import_fb 需要 .FB 文件，得到: {path}')
        self._check_new_name(name, '.FB')
        with open(path, 'rb') as fp:
            data = fp.read()
        f = L.parse(data, 'FB')
        if L.dump(f) != data:
            raise ValueError(f'{path} 读写不一致，不原样导入')
        rows = f['iface']['rows']
        is_st = f.get('body_kind') == 'ST'
        if not is_st:
            self._must_validate(name, f['ladder'])
        fid, fn = self._register(hcp_tool.ST_FB if is_st else hcp_tool.FB, name, '.FB', 'FB', folder=folder)
        self.config = _config_add_fb_height(self.config, fid)
        self._dirty['config'] = True
        self._pending[fn] = data
        if not is_st:
            self._lads[fn] = (f['ladder'], {r['name'].decode('gbk', 'replace').upper() for r in rows})
        self._fb_rows[name.upper()] = rows
        self.log.append(f'导入{"ST " if is_st else ""}功能块 {fn}  id={fid}  {len(data)}字节  接口 {[r["name"].decode("gbk", "replace") for r in rows]}')
        return rows

    def import_fc(self, path, folder=None):
        """把别的工程里现成的 .FC 文件原样导入并登记到清单/folder/config/FCInstTbl.fci。返回接口行。"""
        name, ext = os.path.splitext(os.path.basename(path))
        if ext.upper() != '.FC':
            raise ValueError(f'import_fc 需要 .FC 文件，得到: {path}')
        self._check_new_name(name, '.FC')
        with open(path, 'rb') as fp:
            data = fp.read()
        f = L.parse(data, 'FC')
        if L.dump(f) != data:
            raise ValueError(f'{path} 读写不一致，不原样导入')
        rows = f['iface']['rows']
        is_st = f.get('body_kind') == 'ST'
        if not is_st:
            self._must_validate(name, f['ladder'])
        fid, fn = self._register(hcp_tool.ST_FC if is_st else hcp_tool.FC, name, '.FC', 'FC', folder=folder)
        self.config = _config_add_fb_height(self.config, fid, section='[FUNC_LVT_Heigth]')
        self._dirty['config'] = True
        self._pending[fn] = data
        if not is_st:
            self._lads[fn] = (f['ladder'], {r['name'].decode('gbk', 'replace').upper() for r in rows})
        self._fb_rows[name.upper()] = rows
        self._fci_add(name)
        self.log.append(f'导入{"ST " if is_st else ""}函数 {fn}  id={fid}  {len(data)}字节  接口 {[r["name"].decode("gbk", "replace") for r in rows]}')
        return rows

    def import_stru(self, path):
        """原样导入 .stru 结构体定义文件。"""
        name, ext = os.path.splitext(os.path.basename(path))
        if ext.lower() != '.stru':
            raise ValueError(f'import_stru 需要 .stru 文件，得到: {path}')
        self._check_new_name(name, '.stru')
        with open(path, 'rb') as fp:
            data = fp.read()
        stru_file.parse(data)
        fid = self.man.add_file(hcp_tool.STRU, name, '.stru')
        self._dirty['hcp'] = True
        self._pending[name + '.stru'] = data
        self.log.append(f'导入结构体 {name}.stru  id={fid}  {len(data)}字节')

    def import_enum(self, path):
        """原样导入 .enum 枚举定义文件。"""
        name, ext = os.path.splitext(os.path.basename(path))
        if ext.lower() != '.enum':
            raise ValueError(f'import_enum 需要 .enum 文件，得到: {path}')
        self._check_new_name(name, '.enum')
        with open(path, 'rb') as fp:
            data = fp.read()
        enum_file.parse(data)
        fid = self.man.add_file(hcp_tool.ENUM, name, '.enum')
        self._dirty['hcp'] = True
        self._pending[name + '.enum'] = data
        self.log.append(f'导入枚举 {name}.enum  id={fid}  {len(data)}字节')

    def import_ld_sub(self, path, folder=None):
        """原样导入 .LD 子程序文件。"""
        name, ext = os.path.splitext(os.path.basename(path))
        if ext.upper() != '.LD':
            raise ValueError(f'import_ld_sub 需要 .LD 文件，得到: {path}')
        self._check_new_name(name, '.LD')
        with open(path, 'rb') as fp:
            data = fp.read()
        f = L.parse(data, 'LD')
        if L.dump(f) != data:
            raise ValueError(f'{path} 读写不一致，不原样导入')
        self._must_validate(name, f['ladder'])
        fid, fn = self._register(hcp_tool.LD_SUB, name, '.LD', 'PROG', folder=folder)
        self._pending[fn] = data
        self._lads[fn] = (f['ladder'], set())
        self.log.append(f'导入梯形图子程序 {fn}  id={fid}  {len(data)}字节')

    def import_st_sub(self, path, folder=None):
        """原样导入 .ST 子程序文件。"""
        name, ext = os.path.splitext(os.path.basename(path))
        if ext.upper() != '.ST':
            raise ValueError(f'import_st_sub 需要 .ST 文件，得到: {path}')
        self._check_new_name(name, '.ST')
        with open(path, 'rb') as fp:
            data = fp.read()
        st_file.parse_st(data)
        fid, fn = self._register(hcp_tool.ST_SUB, name, '.ST', 'PROG', folder=folder)
        self._pending[fn] = data
        self.log.append(f'导入 ST 子程序 {fn}  id={fid}  {len(data)}字节')

    @staticmethod
    def _must_validate(name, lad):
        errs = M.validate(lad)
        if errs:
            raise ValueError(f'{name} 的梯形图结构校验没通过: {errs[:5]}')

    # ---- 变量 / 实例（共用一个地址分配器：先到者占低地址，后到者排在所有已占用区之后）
    def struct_names(self):
        return {e['Caption'].upper() for e in self.man.entries() if e['FileType'] == '31'}

    def _canon_type_names(self, file_type):
        return [e['Caption'] for e in self.man.entries() if e['FileType'] == str(file_type)]

    def add_enum(self, name, members):
        """新建枚举类型 <name>.enum。members: [(成员名, int值, 注释)] 或 dict/str 列表。"""
        self._check_new_name(name, '.enum')
        if name.upper() in self.names() or name.upper() in self.struct_names():
            raise ValueError(f'名字已被变量/实例/结构体占用: {name}')
        data = enum_file.build(name, members)
        fid = self.man.add_file(hcp_tool.ENUM, name, '.enum')
        self._dirty['hcp'] = True
        self._pending[name + '.enum'] = data
        parsed_rows = enum_file.parse(data)[2]
        mnames = [r[0].decode('gbk', 'replace') for r in parsed_rows]
        self.log.append(f'枚举 {name}.enum  id={fid}  成员 {mnames}')

    def add_struct(self, name, members):
        """新建结构体类型 <name>.stru。members: [(成员名, 类型, 注释)]，支持基础类型/STRING<n>/嵌套结构体/枚举。"""
        self._check_new_name(name, '.stru')
        if name.upper() in self.names() or name.upper() in self.enum_names():
            raise ValueError(f'名字已被变量/实例/枚举占用: {name}')
        data = stru_file.build(
            name, members,
            struct_names=self._canon_type_names(31),
            enum_names=self._canon_type_names(89),
        )
        fid = self.man.add_file(hcp_tool.STRU, name, '.stru')
        self._dirty['hcp'] = True
        self._pending[name + '.stru'] = data
        self.log.append(f'结构体 {name}.stru  id={fid}  成员 {[m[0] for m in members]}')

    def add_var(self, name, typ, comment='', init=None, retain=False, addr=None):
        if name.upper() in self.names():
            raise ValueError(f'名字已被变量/实例占用: {name}')
        raw_t = typ.strip()
        t_up = raw_t.upper()
        if t_up == 'BYTE' or t_up in ('IP', 'POINTER') or (t_up.startswith('STRING') and '[' not in t_up):
            v = self.vt.add_special(name, typ, comment, init, retain=retain, addr=addr)
            self._dirty['gvt'] = True
            tag = f' 绑定 {addr.upper()}' if addr else (' (保持区, 编译分配)' if retain else ' (编译分配)')
            self.log.append(f'变量 {name} {t_up}{tag}')
            return v
        if t_up in self.enum_names():                   # 枚举变量：类型名写枚举名
            etype = [e['Caption'] for e in self.man.entries() if e['FileType'] == '89' and e['Caption'].upper() == t_up][0]
            edef = self.enum_defs().get(t_up, [])
            init_val = init
            if init_val is None and edef:
                init_val = edef[0][0]                   # AutoShop 规则：不选初值时默认为枚举第一个成员
            elif init_val is not None and edef:
                s_init = str(init_val).strip()
                if '.' in s_init and s_init.split('.', 1)[0].upper() == t_up:
                    s_init = s_init.split('.', 1)[1].strip()
                mem_by_name = {m[0].upper(): m[0] for m in edef}
                mem_by_val = {str(m[1]): m[0] for m in edef}
                if s_init.upper() in mem_by_name:
                    init_val = mem_by_name[s_init.upper()]
                elif s_init in mem_by_val:
                    init_val = mem_by_val[s_init]
                else:
                    raise ValueError(f'枚举变量 {name}({etype}) 的初值 {init!r} 不是合法成员(可选: {[m[0] for m in edef]})')
            v = self.vt.add_enum(name, etype, comment, init=init_val, retain=retain, addr=addr)
            self._dirty['gvt'] = True
            tag = f' 绑定 {addr.upper()}' if addr else (' (保持区)' if retain else '')
            self.log.append(f'枚举变量 {name} : {etype}{tag}')
            return v
        if t_up in self.struct_names():                 # 结构体变量：类型名写结构体名
            stype = [e['Caption'] for e in self.man.entries() if e['FileType'] == '31' and e['Caption'].upper() == t_up][0]
            if not retain and not addr:
                self.vt.next_bit = max(self.vt.next_bit, self._inst_end)
            sbits = self.struct_bits_map()
            v = self.vt.add_struct(name, stype, comment, retain=retain, addr=addr, bits=sbits.get(t_up, 32))
            self._dirty['gvt'] = True
            tag = f' 绑定 {addr.upper()}' if addr else (' (保持区)' if retain else '')
            self.log.append(f'结构体变量 {name} : {stype}{tag}')
            return v
        if '[' in t_up and t_up.endswith(']'):          # 复杂元素 1D/2D 数组：Struct[N] / Struct[M,N] / Enum[M,N] / STRING<L>[M,N]
            base_raw, dims = V.parse_array_spec(raw_t)
            base_up = base_raw.strip().upper()
            if base_up not in V.TYPE_NAMES:
                cnt = dims[0] if len(dims) == 1 else dims[0] * dims[1]
                sm = re.fullmatch(r'STRING(?:<(\d+)>|\((\d+)\))?', base_up)
                if sm:
                    slen = int(sm.group(1) or sm.group(2) or 128)
                    if not (1 <= slen <= 255):
                        raise ValueError(f'STRING 长度必须在 1..255: {typ}')
                    elem_code, elem_stype = V.T_STRING, f'STRING<{slen}>'
                elif base_up in self.struct_names():
                    elem_code = V.T_STRUCT
                    elem_stype = [e['Caption'] for e in self.man.entries() if e['FileType'] == '31' and e['Caption'].upper() == base_up][0]
                elif base_up in self.enum_names():
                    elem_code = V.T_ENUM
                    elem_stype = [e['Caption'] for e in self.man.entries() if e['FileType'] == '89' and e['Caption'].upper() == base_up][0]
                else:
                    elem_code = None
                if elem_code is not None:
                    ebits = None
                    if elem_code == V.T_STRUCT:
                        if not retain and not addr:
                            self.vt.next_bit = max(self.vt.next_bit, self._inst_end)
                        ebits = self.struct_bits_map().get(base_up, 32)
                    elif elem_code == V.T_ENUM:
                        if not retain and not addr:
                            self.vt.next_bit = max(self.vt.next_bit, self._inst_end)
                        ebits = 32
                    v = self.vt.add_typed_array(
                        name, elem_code, elem_stype, cnt, comment=comment, init=init,
                        retain=retain, addr=addr, elem_bits=ebits, dims=dims if len(dims) == 2 else None,
                    )
                    self._dirty['gvt'] = True
                    dim_s = ','.join(str(x) for x in dims)
                    tag = f' 绑定 {addr.upper()}' if addr else (' (保持区)' if retain else '')
                    self.log.append(f'数组变量 {name} : {elem_stype}[{dim_s}]{tag}')
                    return v
        if not retain and not addr:
            self.vt.next_bit = max(self.vt.next_bit, self._inst_end)
        v = self.vt.add(name, typ, comment, init, retain=retain, addr=addr)
        self._dirty['gvt'] = True
        if addr:
            pos_desc = f'绑定 {addr.upper()}'
        elif retain:
            pos_desc = f'保持区位地址 {v["m2"] - V.RETAIN_BASE}'
        else:
            pos_desc = f'位地址 {v["m2"] - V.AUTO_BASE}'
        self.log.append(f'变量 {name} {typ}  {pos_desc}')
        return v

    def add_instance(self, inst, fb, members=True, init=None):
        """members=True：成员串按 FB 接口填满、x1=0x100(与"功能块实例"表里建的、AutoShop 存过的完全一样)；
        False：成员串空、x1=0(与在调用对话框里新建的一样)。init 可传 {成员名: 实例级初值} 覆盖默认值。"""
        if inst.upper() in self.names():
            raise ValueError(f'名字已被变量/实例占用: {inst}')
        if not inst.isascii():                  # AutoShop 自己新建实例时会把中文名转成拼音(FB_演示 -> FB_YANSHI)
            raise ValueError(f'实例名请用 ASCII 字符: {inst}')
        rows = self.fb_rows(fb)
        if rows is None:
            raise FileNotFoundError(f'找不到功能块 {fb}')
        if members and not init and any(r['kind'] in (128, 0x40, 0x100, 0x800, 0x4000) for r in rows):
            members = False         # 含数组/结构体/嵌套FB/STRING/枚举成员时退回空成员串，由 AutoShop 补全
        sbits = self.struct_bits_map()
        bits = F.bits_upper_bound(rows, sbits)
        base = _align(max(self.vt.next_bit, self._inst_end), 32)
        mem_bytes = F.member_list(rows, init_overrides=init) if (members or init) else b''
        x = self.fbi.add(inst, fb, F.AUTO_BASE + base, mem_bytes, x1=0x100 if mem_bytes else 0)
        self._inst_end = base + bits
        self._dirty['fbi'] = True
        self.log.append(f'实例 {inst} ({fb})  位地址 {base}..{base + bits}  成员串{"满" if mem_bytes else "空"}')
        return x

    # ---- EtherCAT 配置：整套从用户在 AutoShop 里配好的工程搬过来(EtherCat.dat 的生成规则还没吃透，不自造)
    def import_ecat(self, src_dir):
        """把 src_dir(AutoShop 工程目录)里的 EtherCat.dat / EtherCat.tmp / SYS_ETHERCAT.ecgvt 原样放进本工程。
        EtherCat.dat 末 4 字节是前面内容的 CRC32(小端)，先校验，防止拿到被改坏/写到一半的文件。"""
        dat = os.path.join(src_dir, 'EtherCat.dat')
        with open(dat, 'rb') as f:
            d = f.read()
        if len(d) < 8 or zlib.crc32(d[:-4]) != int.from_bytes(d[-4:], 'little'):
            raise ValueError(f'{dat} 的 CRC32 校验不过(文件不完整或被改动)')
        self._pending['EtherCat.dat'] = d
        self._pending['EtherCat.tmp'] = d
        gv = os.path.join(src_dir, 'SYS_ETHERCAT.ecgvt')
        if os.path.exists(gv):
            with open(gv, 'rb') as f:
                self._pending['SYS_ETHERCAT.ecgvt'] = f.read()
        self._ecat_cache = None
        ecat_end = self._compute_auto_end(self.struct_bits_map())
        self._inst_end = max(self._inst_end, ecat_end)
        self.vt.next_bit = max(self.vt.next_bit, self._inst_end)
        axes = extract_ecat_axes(d)
        devs = [m.group(1).decode('ascii', 'replace')
                for m in re.finditer(rb'([A-Za-z0-9]+_[A-Za-z0-9_]*?)_(\d+\.\d+\.\d+\.\d+|V\d[\d.]*|\d{4,}\w*)#', d)]
        self.log.append(f'EtherCAT 配置取自 {src_dir}: {len(d)} 字节, CRC 通过, 轴 {axes or "(无)"}, 设备 {devs or "(未识别名称)"}')

    # ---- ECAT / EIP 符号表
    def _load_ecat_cache(self):
        if self._ecat_cache is not None:
            return self._ecat_cache
        axes = set()
        if self._exists('EtherCat.dat'):
            axes = {a.upper() for a in extract_ecat_axes(self._read('EtherCat.dat'))}
        evars = {}
        for gfn in ('SYS_ETHERCAT.ecgvt', 'SYS_EIP.eIPgvt'):
            if self._exists(gfn):
                try:
                    for v in V.parse(self._read(gfn))['vars']:
                        evars[v['name'].decode('gbk', 'replace').upper()] = v
                except Exception:
                    pass
        self._ecat_cache = (axes, evars)
        return self._ecat_cache

    def ecat_axes(self):
        return self._load_ecat_cache()[0]

    def ecat_vars(self):
        return self._load_ecat_cache()[1]

    def _in_ecat(self, tok):
        """轴名(Axis_0 等)或 SYS_ETHERCAT/SYS_EIP 变量表中精确存在的符号。"""
        u = tok.upper()
        axes, evars = self._load_ecat_cache()
        return u in axes or u in evars

    def unknown_operands(self, lad, extra=()):
        known = self.names() | {e.upper() for e in extra}
        subs = self.sub_names()
        enums = self.enum_names()
        bad = []
        for eid, t, tok, is_inst in operand_tokens(lad):
            u = tok.upper()
            if is_inst:
                if u not in known:
                    bad.append((eid, tok, '未登记的功能块实例'))
            elif u in known or _RAW.match(tok) or u in subs or self._in_ecat(tok):
                continue
            elif '.' in u and (u.split('.')[0] in known or u.split('.')[0] in enums):
                continue
            elif '[' in u and u.split('[')[0].split('.')[0] in known:      # 数组元素 Receive[1]
                continue
            else:
                bad.append((eid, tok, '既不是直接地址也不在变量表/实例表里'))
        return bad

    def coils(self):
        """全工程 .LD 的 OUT 线圈占用：{操作数大写: [文件名...]}。本次新增/替换的文件用新内容，其余读磁盘上的 .LD。"""
        use = {}
        files = {e['FileName'] for e in self.man.entries() if e['FileType'] in ('1', '45', '46')}
        for fn in sorted(files | set(self._pending)):
            if not fn.upper().endswith('.LD'):
                continue
            if fn in self._lads:
                lad = self._lads[fn][0]
            elif os.path.exists(self._p(fn)):
                with open(self._p(fn), 'rb') as fp:
                    lad = L.parse(fp.read(), 'LD')['ladder']
            else:
                continue
            for e in lad['elements']:
                toks = _split_tokens(e['text'].decode('gbk', 'replace'))
                if e['type'] == M.OUT and len(toks) == 1:
                    use.setdefault(toks[0].upper(), []).append(fn)
        return use

    def local_coils(self):
        """单个 .FB / .FC 内部的双线圈占用：[(文件名, 操作数大写, 次数)]。"""
        dups = []
        files = {e['FileName'] for e in self.man.entries() if e['FileType'] in ('45', '46')}
        for fn in sorted(files | set(self._pending)):
            if not fn.upper().endswith(('.FB', '.FC')):
                continue
            if fn in self._lads:
                lad = self._lads[fn][0]
            elif fn in self._pending:
                parsed = L.parse(self._pending[fn], fn.rsplit('.', 1)[1])
                if parsed.get('body_kind') == 'ST':
                    continue
                lad = parsed['ladder']
            elif os.path.exists(self._p(fn)):
                with open(self._p(fn), 'rb') as fp:
                    parsed = L.parse(fp.read(), fn.rsplit('.', 1)[1])
                if parsed.get('body_kind') == 'ST':
                    continue
                lad = parsed['ladder']
            else:
                continue
            cnt = {}
            for e in lad['elements']:
                toks = _split_tokens(e['text'].decode('gbk', 'replace'))
                if e['type'] == M.OUT and len(toks) == 1:
                    op = toks[0].upper()
                    cnt[op] = cnt.get(op, 0) + 1
            for op, n in sorted(cnt.items()):
                if n > 1:
                    dups.append((fn, op, n))
        return dups

    def check(self):
        """兼容旧调用：转交统一内部编译检查，返回所有错误与双线圈警告列表。"""
        errs, warns = self.compile()
        return errs + [w for w in warns if '双线圈' in w]

    # ---- 落盘
    def compile(self):
        """内部编译(见 compile_check.py)：返回 (错误, 警告)。"""
        import compile_check
        return compile_check.compile_project(self)

    def set_sys_config(self, params=None, com_ports=None):
        """修改 Config.sdt 系统参数与串口配置 (未改动的字节原样保留)。"""
        p = self._p('Config.sdt')
        if 'Config.sdt' in self._pending:
            raw = self._pending['Config.sdt']
        else:
            with open(p, 'rb') as fp:
                raw = fp.read()
        sc = SC.SysConfig.parse(raw)
        if params:
            for k, v in params.items():
                sc.set_param(k, v)
        if com_ports:
            for cp in com_ports:
                cp = dict(cp)
                pid = cp.pop('port_id', cp.pop('port', 0))
                sc.set_com_port(port_id=pid, **cp)
        self._pending['Config.sdt'] = sc.dump()
        self.log.append(f'   系统配置 Config.sdt  串口={len(sc.com_ports)}')
        return sc

    def set_port_config(self, **kwargs):
        """修改 PortConfig.cfg CAN 端口配置。"""
        p = self._p('PortConfig.cfg')
        if 'PortConfig.cfg' in self._pending:
            raw = self._pending['PortConfig.cfg']
        else:
            with open(p, 'rb') as fp:
                raw = fp.read()
        pc = SC.PortConfig.parse(raw)
        pc.update(**kwargs)
        self._pending['PortConfig.cfg'] = pc.dump()
        self.log.append(f'   CAN端口配置 PortConfig.cfg  {pc.baudrate_kbps}kbps 站号={pc.station_id}')
        return pc

    def set_device_comments(self, items):
        """批量写入软元件符号/注释表 (VarList.gdt)。

        items 支持 dict ({'X0': '急停按钮', ...}) 或 list ([{'address': 'X0', 'comment': '急停', 'name': ''}, ...])。
        """
        p = self._p('VarList.gdt')
        if 'VarList.gdt' in self._pending:
            raw = self._pending['VarList.gdt']
        else:
            with open(p, 'rb') as fp:
                raw = fp.read()
        gdt = GDT.GdtTable.parse(raw)
        if isinstance(items, dict):
            for addr, val in items.items():
                if isinstance(val, dict):
                    gdt.set(addr, comment=val.get('comment', ''), name=val.get('name', ''))
                else:
                    gdt.set(addr, comment=str(val))
        else:
            for it in items:
                gdt.set(it['address'], comment=it.get('comment', ''), name=it.get('name', ''))
        self._pending['VarList.gdt'] = gdt.dump()
        self.log.append(f'   软元件注释表 VarList.gdt  {len(gdt.items)}条')
        return gdt

    def set_watch_table(self, entries, filename='MAIN.mon'):
        """写入元件监控表 (MAIN.mon 或 H530QUICKMONTABLE.qmt)。"""
        p = self._p(filename)
        if filename in self._pending:
            raw = self._pending[filename]
        else:
            with open(p, 'rb') as fp:
                raw = fp.read()
        mt = MON.MonTable.parse(raw)
        mt.set_entries(entries)
        self._pending[filename] = mt.dump()
        self.log.append(f'   元件监控表 {filename}  {len(entries)}项')
        return mt

    def save(self, check=True, allow_double_coil=False):
        if check:
            errs, warns = self.compile()
            blocking = list(errs)
            if not allow_double_coil:
                blocking += [w for w in warns if '双线圈' in w]     # 默认拦住双线圈，可显式 allow_double_coil=True 放行
            self.warnings = [w for w in warns if w not in blocking]
            if blocking:
                raise ValueError('内部编译没通过，未写入任何文件:\n  ' + '\n  '.join(blocking))
            for w in self.warnings:
                self.log.append('编译警告: ' + w)
        for fn in self._removed:
            fp = self._p(fn)
            if os.path.exists(fp):
                os.remove(fp)
        for fn, data in self._pending.items():
            with open(self._p(fn), 'wb') as f:
                f.write(data)
        if self._dirty['gvt']:
            g = {'header': self.vt.header, 'lvt': self.vt.lvt, 'vars': self.vt.vars}
            if 'trailer' in self.gvt:                       # 变量表尾部若有额外字节，原样保留
                g['trailer'] = self.gvt['trailer']
            with open(self._p(GVT), 'wb') as f:
                f.write(V.dump(g))
        if self._dirty['fbi']:
            with open(self._p(FBI), 'wb') as f:
                f.write(self.fbi.dump())
        if self._dirty['folder']:
            with open(self._p('folder.txt'), 'wb') as f:
                f.write(self.folder.text().encode('gbk'))
        if self._dirty['config']:
            with open(self._p('config.ini'), 'wb') as f:
                f.write(self.config.encode('gbk'))
        if self._dirty['hcp']:
            self.man.touch()
            self.man.save(self.hcp_path)
        done = sorted(self._pending)
        self._pending.clear()
        self._removed.clear()
        self._lads.clear()
        for k in self._dirty:
            self._dirty[k] = False
        return done


if __name__ == '__main__':
    import sys
    p = Project(sys.argv[1])
    print('清单条目', len(p.man.entries()), '变量', len(p.vt.vars), '实例', len(p.fbi.records))
    print('变量区末位', p.vt.next_bit, ' 保持区末位', p.vt.next_retain_bit, ' 实例区末位(保守)', p._inst_end)
    print('PROG:', p.folder.files('PROG'))
    print('FB  :', p.folder.files('FB'))
    print('FC  :', p.folder.files('FC'))


# ------------------------------------------------------------------ 整工程自检（不需要 AutoShop）
def _check_spans(spans, area_name, probs):
    spans.sort()
    end, who = -1, None
    for a, n, lab in spans:
        if a < end:
            probs.append(f'{area_name}位地址重叠: {who} (到 {end}) 与 {lab} (从 {a})')
        if a + n > end:
            end, who = a + n, lab


def verify(root):
    """返回问题列表(空 = 通过)：清单/folder.txt/磁盘文件一致，所有 .LD/.FB/.FC/.ST/.stru 能解析并逐字节写回，
    实例表和变量表可解析、变量名唯一、普通区与保持区的位地址互不重叠。"""
    probs = []
    p = Project(root)
    ents = p.man.entries()
    pou = [e for e in ents if e['FileType'] in ('1', '45', '46', '80', '81', '82')]
    for e in pou:
        if not os.path.exists(p._p(e['FileName'])):
            probs.append(f'清单有 {e["FileName"]} 但磁盘上没有')
    listed = set(p.folder.files('PROG')) | set(p.folder.files('FB')) | set(p.folder.files('FC'))
    want = {e['FileName'] for e in pou}
    if not ({'MAIN.LD', 'MAIN.ST'} & {x.upper() for x in want}):
        want.add('MAIN.LD')
    for fn in sorted(want - listed):
        probs.append(f'folder.txt 缺 {fn}')
    for fn in sorted(listed - want):
        probs.append(f'folder.txt 多出 {fn}')
    ids = [e['id'] for e in ents]
    if len(set(ids)) != len(ids):
        probs.append('清单 file id 有重复')
    if ids and int(p.man.top('MaxFileID')) <= max(ids):
        probs.append('MaxFileID 没有大于现有最大 id')
    for e in pou:
        fn, path = e['FileName'], p._p(e['FileName'])
        if not os.path.exists(path):
            continue
        with open(path, 'rb') as fp:
            data = fp.read()
        try:
            if fn.upper().endswith(('.LD', '.FB', '.FC')):
                f = L.parse(data, fn.rsplit('.', 1)[1])
                if L.dump(f) != data:
                    probs.append(f'{fn} 解析后写回不一致')
                if f.get('body_kind') != 'ST':
                    errs = M.validate(f['ladder'])
                    if errs:
                        probs.append(f'{fn} 结构校验: {errs[:3]}')
            else:
                st_file.parse_st(data)
        except Exception as ex:                              # noqa
            probs.append(f'{fn} 解析失败: {ex!r}')
    for e in ents:
        if e['FileType'] == '31':
            fn, path = e['FileName'], p._p(e['FileName'])
            if not os.path.exists(path):
                probs.append(f'清单有结构体 {fn} 但磁盘上没有')
            else:
                try:
                    with open(path, 'rb') as fp:
                        stru_file.parse(fp.read())
                except Exception as ex:
                    probs.append(f'{fn} 解析失败: {ex!r}')
        elif e['FileType'] == '89':
            fn, path = e['FileName'], p._p(e['FileName'])
            if not os.path.exists(path):
                probs.append(f'清单有枚举 {fn} 但磁盘上没有')
            else:
                try:
                    with open(path, 'rb') as fp:
                        enum_file.parse(fp.read())
                except Exception as ex:
                    probs.append(f'{fn} 解析失败: {ex!r}')
    if F.InstTable.parse(p.fbi.dump()).dump() != p.fbi.dump():
        probs.append('实例表写回不一致')
    names = [v['name'].decode('gbk', 'replace').upper() for v in p.vt.vars]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        probs.append(f'变量名重复: {sorted(dup)[:5]}')
    inst_names = [x.name.decode('gbk', 'replace').upper() for x in p.fbi.records]
    if len(set(inst_names)) != len(inst_names):
        probs.append('实例名重复')
    clash = set(names) & set(inst_names)
    if clash:
        probs.append(f'实例名与变量名重复: {sorted(clash)}')
    # 位地址占用(普通自动区 + 保持自动区，含 STRUCT/STRING/BYTE 与 ECAT/EIP 变量)
    sbits = p.struct_bits_map()
    auto_spans, retain_spans = [], []
    for v in p.vt.vars:
        if v['addr']:
            continue
        bits = V.var_bits(v, sbits)
        vlab = 'var ' + v['name'].decode('gbk', 'replace')
        if V.AUTO_BASE <= v['m2'] < V.AUTO_BASE + V.AREA_SPAN:
            auto_spans.append((v['m2'] - V.AUTO_BASE, bits, vlab))
        elif V.RETAIN_BASE <= v['m2'] < V.RETAIN_BASE + V.AREA_SPAN:
            retain_spans.append((v['m2'] - V.RETAIN_BASE, bits, vlab))
    insts = sorted([x for x in p.fbi.records if F.AUTO_BASE <= x.base < F.AUTO_BASE + F.AREA_SPAN],
                   key=lambda x: x.base)
    for i, x in enumerate(insts):
        rows = p.fb_rows(x.fb)
        bits = F.bits_min_bound(rows, sbits) if rows is not None else 32
        if i + 1 < len(insts):
            bits = min(bits, insts[i + 1].base - x.base)
        auto_spans.append((x.base - F.AUTO_BASE, bits, 'inst ' + x.name.decode('gbk', 'replace')))
    _check_spans(auto_spans, '普通区', probs)
    _check_spans(retain_spans, '保持区', probs)
    return probs
