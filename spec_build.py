r"""需求入口：用一个 JSON 描述要生成的 AutoShop 工程，一条命令生成或增量改造整个工程。

    python spec_build.py <需求.json> [--out <输出目录>] [--rebuild]
                         [--template <空模板目录>] [--base <已有工程目录>] [--allow-double-coil]

输出目录默认 ..\生成\<工程名>；已存在时加 --rebuild(仅允许覆盖 生成\ 下或已有 .hcp 的工程目录)。
生成后自动做内部编译，有错误就不写盘并给出原因。

需求文件字段要点：
  name          工程名(默认 PROJ)；desc 可选工程描述
  template      可选空模板目录(默认 模板/空模板_H6UA8，支持替换为任意机型空模板)
  base_project  可选已有工程目录(设置后进入增量改造模式，原工程不动)
  ecat_from     从已配好的 AutoShop 工程搬入 EtherCAT 配置
  import_enums  原样导入外部 .enum 文件 [路径, ...]
  enums         自定义枚举 [{name, members:[{name, value, comment} | "NAME"]}]
  import_strus  原样导入外部 .stru 文件 [路径, ...]
  structs       自定义结构体 [{name, members:[{name, type, comment}]}]（支持嵌套结构体与枚举成员）
  vars          全局变量 [{name, type, comment, init, retain, addr}]（支持枚举、结构体/枚举/STRING 数组）
  import_fbs    原样导入外部 .FB [路径 或 {path, folder}]
  import_fcs    原样导入外部 .FC [路径 或 {path, folder}]
  fbs           功能块 [{name, folder, lang(LD/ST), mode(add/replace/append), vars:[...], networks:[...]|code:...}]
  fcs           函数   [{name, folder, lang(LD/ST), mode(add/replace), vars:[...], networks:[...]|code:...}]
  instances     实例   [{name(ASCII), fb, init:{成员名: 实例初值}}]
  subs          子程序 [{name, type(LD/INT/ST), folder, mode(add/replace/append), networks:[...]|code:...}]
  main          {networks:[...]} 替换主程序 | {append_networks:[...]} 向主程序末尾追加网络

梯级写法  "条件 => 动作1; 动作2"
  条件  X0 常开 | /X0 常闭 | ^X0 上升沿 | ~X0 下降沿 | {LD> D0 K10} 比较接点
        MEP 能流上升沿 | MEF 能流下降沿 | ! 或 INV 能流取反
        & 串联 | | 并联 | ( ) 分组；条件为空表示直连左母线
  动作  (Y0) 线圈 | (S M0)/(R M0) 置位/复位线圈 | OUT T0 K100 定时器/计数器输出
        [子条件 => 动作1; 动作2] 带独立分支条件的并行输出分支
        FB 实例(引脚=变量, ... | 按位也可) | FC 函数(引脚=变量, ... | 按位也可)
        TON/TOF/TP/TAC 变量 K100 [复位] [当前值] | TONR(PT=K100, R=..., Q=..., ET=...) | 任意 BLK(...)
        其余整条当普通指令，如 CALL SBR_x、MOV K5 D0
"""
import argparse
import glob
import json
import os
import re
import shutil
import sys

import new_project as NP
import project as PJ
from blk_lib import BLK
from fb_model import Var, fc_row
from ld_model import (
    And, BlockLeaf, Branch, C, CMPC, F, FB, FC, INSTR, INVC, MEFC, MEPC, N, Network, OUTC, Or, P, Rung, TON,
)
from ld_model import BLK as BLKT

HERE = os.path.dirname(os.path.abspath(__file__))
GEN = os.path.normpath(os.path.join(HERE, '..', '生成'))


class SpecError(Exception):
    pass


# ------------------------------------------------------------------ 条件解析
def _tokenize(s):
    toks, i, n = [], 0, len(s)
    while i < n:
        ch = s[i]
        if ch.isspace():
            i += 1
        elif ch in '&|()':
            toks.append(ch)
            i += 1
        elif ch == '!':
            if i + 1 < n and not s[i + 1].isspace() and s[i + 1] not in '&|)':
                raise SpecError(f'常闭触点请用 "/{s[i + 1:].split()[0]}"，能流取反请独立写 "& INV" 或 "& !": {s}')
            toks.append(('INV', ''))
            i += 1
        elif ch == '{':
            j = s.find('}', i)
            if j < 0:
                raise SpecError(f'比较接点缺少 }}: {s}')
            toks.append(('CMP', s[i + 1:j].strip()))
            i = j + 1
        elif ch in ("'", '"'):
            j = s.find(ch, i + 1)
            if j < 0:
                raise SpecError(f'字符串缺少闭合引号: {s}')
            toks.append(s[i:j + 1])
            i = j + 1
        else:
            j = i
            while j < n and not s[j].isspace() and s[j] not in '&|(){!':
                j += 1
            toks.append(s[i:j])
            i = j
    return toks


def parse_cond(s):
    toks = _tokenize(s)
    if not toks:
        return None
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def take():
        pos[0] += 1
        return toks[pos[0] - 1]

    def expr():
        items = [term()]
        while peek() == '|':
            take()
            items.append(term())
        return items[0] if len(items) == 1 else Or(*items)

    def term():
        items = [factor()]
        while peek() == '&':
            take()
            items.append(factor())
        return items[0] if len(items) == 1 else And(*items)

    def factor():
        t = peek()
        if t is None:
            raise SpecError(f'条件不完整: {s}')
        take()
        if t == '(':
            e = expr()
            if peek() != ')':
                raise SpecError(f'括号不配对: {s}')
            take()
            return e
        if isinstance(t, tuple):
            return CMPC(t[1]) if t[0] == 'CMP' else INVC()
        if t in ('&', '|', ')'):
            raise SpecError(f'条件语法错误: {s}')
        u = t.upper()
        if u == 'MEP':
            return MEPC()
        if u == 'MEF':
            return MEFC()
        if u == 'INV':
            return INVC()
        if t[0] == '/':
            return N(t[1:])
        if t[0] == '^':
            return P(t[1:])
        if t[0] == '~':
            return F(t[1:])
        return C(t)

    e = expr()
    if peek() is not None:
        raise SpecError(f'条件语法错误(多余内容): {s}')
    return e


# ------------------------------------------------------------------ 动作拆分与参数绑定
def _split_top(s, sep):
    """按顶层分隔符 sep 拆分字符串，尊重 ()、[]、{} 及单/双引号嵌套。"""
    out, cur = [], []
    p_dep = b_dep = c_dep = 0
    quote = None
    for ch in s:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            cur.append(ch)
            continue
        if ch == '(':
            p_dep += 1
        elif ch == ')':
            p_dep -= 1
        elif ch == '[':
            b_dep += 1
        elif ch == ']':
            b_dep -= 1
        elif ch == '{':
            c_dep += 1
        elif ch == '}':
            c_dep -= 1
        if ch == sep and p_dep == 0 and b_dep == 0 and c_dep == 0:
            out.append(''.join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if quote is not None:
        raise SpecError(f'字符串缺少闭合引号: {s}')
    if p_dep != 0 or b_dep != 0 or c_dep != 0:
        raise SpecError(f'括号不配对: {s}')
    tail = ''.join(cur).strip()
    if tail or out:
        out.append(tail)
    return out


def _split_actions(s):
    return [x for x in _split_top(s, ';') if x]


def _partition_top_arrow(s):
    """查找顶层的 '=>'，忽略 [] / () / 引号内部。返回 (left, sep, right)。"""
    p_dep = b_dep = c_dep = 0
    quote = None
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if quote:
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == '(':
            p_dep += 1
        elif ch == ')':
            p_dep -= 1
        elif ch == '[':
            b_dep += 1
        elif ch == ']':
            b_dep -= 1
        elif ch == '{':
            c_dep += 1
        elif ch == '}':
            c_dep -= 1
        elif p_dep == 0 and b_dep == 0 and c_dep == 0 and s[i:i + 2] == '=>':
            return s[:i], '=>', s[i + 2:]
        i += 1
    return s, '', ''


def _bind_pins(name, body, ins_p, outs_p, orig):
    """统一解析 BLK / FB / FC 的引脚实参：
    支持：1) 按引脚名写(忽略大小写，可不写 '|'，未写引脚自动补 '-')；
         2) 按顺序写(以 '|' 分隔入参与出参，支持空串留空)。"""
    parts = _split_top(body, '|')
    if len(parts) > 2:
        raise SpecError(f'{name} 调用最多允许一个 "|": {orig}')
    left = parts[0] if parts else ''
    right = parts[1] if len(parts) == 2 else ''
    has_pipe = len(parts) == 2

    def split_csv(txt):
        if not txt.strip():
            return []
        return [x.strip() for x in _split_top(txt, ',')]

    def fill(text, pins):
        items = split_csv(text)
        if not items:
            if not pins:
                return []
            if '=' in body:
                return ['-'] * len(pins)
            raise SpecError(f'{name} 需要 {len(pins)} 个引脚 {pins}，未提供值(留空请写 "-"): {orig}')
        if all('=' in x for x in items):
            pin_map = {p.upper(): p for p in pins}
            d = {}
            for x in items:
                k, _, v = x.partition('=')
                ku = k.strip().upper()
                if ku not in pin_map:
                    raise SpecError(f'{name} 没有引脚 {k.strip()}(可用: {pins}): {orig}')
                d[pin_map[ku]] = v.strip() or '-'
            return [d.get(p, '-') for p in pins]
        if any('=' in x for x in items):
            raise SpecError(f'{name} 不能混用按位置与按名称传参: {orig}')
        if len(items) != len(pins):
            raise SpecError(f'{name} 需要 {len(pins)} 个引脚 {pins}，给了 {len(items)} 个: {orig}')
        return [x or '-' for x in items]

    # 无 '|' 且全为 key=val：自动按入参/出参引脚名分流
    if not has_pipe and left.strip():
        kv = split_csv(left)
        if kv and all('=' in x for x in kv):
            in_map = {p.upper(): p for p in ins_p}
            out_map = {p.upper(): p for p in outs_p}
            in_d, out_d = {}, {}
            for x in kv:
                k, _, v = x.partition('=')
                ku = k.strip().upper()
                if ku in in_map:
                    in_d[in_map[ku]] = v.strip() or '-'
                elif ku in out_map:
                    out_d[out_map[ku]] = v.strip() or '-'
                else:
                    raise SpecError(f'{name} 没有引脚 {k.strip()}(可用: {ins_p + outs_p}): {orig}')
            return [in_d.get(p, '-') for p in ins_p], [out_d.get(p, '-') for p in outs_p]
        if not kv:
            return ['-'] * len(ins_p), ['-'] * len(outs_p)
    if not body.strip():
        return ['-'] * len(ins_p), ['-'] * len(outs_p)
    return fill(left, ins_p), fill(right, outs_p)


class Builder:
    def __init__(self, p, spec):
        self.p = p
        self.fb_pins = {}                       # FB/FC 名大写 -> (入参名, 出参名, inout名)
        self.inst_fb = {
            x.name.decode('gbk', 'replace').upper(): x.fb.decode('gbk', 'replace')
            for x in p.fbi.records
        }
        self.spec = spec

    def pins(self, fb):
        key = fb.upper()
        if key not in self.fb_pins:
            rows = self.p.fb_rows(fb)
            if rows is None:
                raise SpecError(f'功能块/函数 {fb} 不存在')
            ins = [r['name'].decode('gbk') for r in rows if r['usage'] in (1, 3)]      # in-out 排在输入侧
            outs = [r['name'].decode('gbk') for r in rows if r['usage'] == 2]
            io = [r['name'].decode('gbk') for r in rows if r['usage'] == 3]
            self.fb_pins[key] = (ins, outs, io)
        return self.fb_pins[key]

    def action(self, a):
        if not a:
            raise SpecError('空动作')
        # 带独立分支条件的并行输出: [子条件 => 动作1; 动作2]
        if a.startswith('[') and a.endswith(']'):
            inner = a[1:-1].strip()
            cond, sep, acts = _partition_top_arrow(inner)
            if not sep:
                raise SpecError(f'输出分支 [...] 缺少 "=>": {a}')
            sub_acts = [self.action(x) for x in _split_actions(acts)]
            if not sub_acts:
                raise SpecError(f'输出分支没有动作: {a}')
            return Branch(parse_cond(cond), sub_acts)
        # 线圈 (Y0) / 置位复位线圈 (S M0)/(R M0) / 括号包裹的多操作数输出 (OUT T0 K100)
        m = re.match(r'^\(\s*(.+?)\s*\)$', a)
        if m:
            inner = m.group(1).strip()
            if ' ' not in inner and '\t' not in inner:
                return OUTC(inner)
            ms = re.match(r'^(S|R)\s+(\S+)$', inner, re.I)
            if ms:
                op = 'SET' if ms.group(1).upper() == 'S' else 'RST'
                return INSTR(f'{op} {ms.group(2)}')
            if re.match(r'^OUT\s+\S+', inner, re.I):
                return OUTC(inner)
        if re.match(r'^OUT\s+\S+\s+\S+', a, re.I):
            return OUTC(a)
        m = re.match(r'^FB\s+(\S+?)\s*\((.*)\)$', a, re.S)
        if m:
            inst, body = m.group(1), m.group(2)
            if inst.upper() not in self.inst_fb:
                raise SpecError(f'实例 {inst} 没有在 instances 里定义: {a}')
            fb = self.inst_fb[inst.upper()]
            ins_p, outs_p, io_p = self.pins(fb)
            ins, outs = _bind_pins(fb, body, ins_p, outs_p, a)
            return BlockLeaf(FB, fb, ins, outs, ins_p, outs_p, inst=inst, inout=io_p)
        m = re.match(r'^FC\s+(\S+?)\s*\((.*)\)$', a, re.S)
        if m:
            fc, body = m.group(1), m.group(2)
            ins_p, outs_p, io_p = self.pins(fc)
            ins, outs = _bind_pins(fc, body, ins_p, outs_p, a)
            return BlockLeaf(FC, fc, ins, outs, ins_p, outs_p, inout=io_p)
        m = re.match(r'^([A-Za-z_]\w*)\s*\((.*)\)$', a, re.S)
        if m and m.group(1) in BLK:
            return self.blk(m.group(1), m.group(2), a)
        m = re.match(r'^(TON|TOF|TP|TAC)\s+(\S+)\s+(\S+)(?:\s+(\S+))?(?:\s+(\S+))?$', a, re.I)
        if m:
            kw = m.group(1).upper()
            q_var, preset, rst, et = m.group(2), m.group(3), m.group(4) or '-', m.group(5) or '-'
            if kw == 'TON':
                return TON(q_var, preset, rst, et)
            bname = {'TOF': 'TOFR', 'TP': 'TPR', 'TAC': 'TACR'}[kw]
            en, w28, ins_p, outs_p = BLK[bname]
            return BlockLeaf(BLKT, bname, [preset, rst], [q_var, et], ins_p, outs_p, enable=en, w28=w28)
        return INSTR(a)

    def blk(self, name, body, a):
        en, w28, ins_p, outs_p = BLK[name]
        ins, outs = _bind_pins(name, body, ins_p, outs_p, a)
        return BlockLeaf(BLKT, name, ins, outs, ins_p, outs_p, enable=en, w28=w28)

    def rung(self, text):
        cond, sep, acts = _partition_top_arrow(text)
        if not sep:
            raise SpecError(f'梯级缺少 "=>": {text}')
        actions = [self.action(a) for a in _split_actions(acts)]
        if not actions:
            raise SpecError(f'梯级没有动作: {text}')
        return Rung(parse_cond(cond), actions)

    def networks(self, nets):
        out = []
        for n in nets:
            if isinstance(n, str):
                n = {'rungs': [n]}
            out.append(Network(n.get('title'), [self.rung(r) for r in n['rungs']]))
        return out


def _resolve_path(raw_path, base_dir=None):
    if os.path.isabs(raw_path):
        return raw_path
    candidates = []
    if base_dir:
        candidates.append(os.path.normpath(os.path.join(base_dir, raw_path)))
    candidates.append(os.path.normpath(os.path.join(HERE, raw_path)))
    candidates.append(os.path.abspath(raw_path))
    for c in candidates:
        if os.path.exists(c):
            return c
    return candidates[0]


def _unpack_import(item):
    if isinstance(item, dict):
        return item['path'], item.get('folder')
    return item, None


def build(spec, dst, base_dir=None, template=None, base_project=None, allow_double_coil=False, plc_model=None):
    name = spec.get('name') or 'PROJ'
    base_proj = base_project or spec.get('base_project')
    target_model = plc_model or spec.get('plc_model')
    if base_proj:
        p = PJ.Project.clone(_resolve_path(base_proj, base_dir), dst)
        if target_model:
            p.man.set_plc_model(target_model)
            p._dirty['hcp'] = True
    else:
        tpl = template or spec.get('template')
        tpl_dir = _resolve_path(tpl, base_dir) if tpl else NP.EMPTY_TEMPLATE
        p = NP.clone_empty(dst, name, template=tpl_dir, desc=spec.get('desc'), plc_model=target_model, save_hcp=False)

    b = Builder(p, spec)

    # ---- 第一阶段：导入硬件/枚举/结构体/变量/外部 POU，并预登记所有 FB/FC 接口与实例映射
    if spec.get('ecat_from'):
        p.import_ecat(_resolve_path(spec['ecat_from'], base_dir))
    for ep in spec.get('import_enums', []):
        p.import_enum(_resolve_path(ep, base_dir))
    for en in spec.get('enums', []):
        p.add_enum(en['name'], en['members'])
    for sp in spec.get('import_strus', []):
        p.import_stru(_resolve_path(sp, base_dir))
    for st in spec.get('structs', []):
        p.add_struct(st['name'], [(m['name'], m.get('type', 'REAL'), m.get('comment', '')) for m in st['members']])

    snames = p._canon_type_names(31)
    enames = p._canon_type_names(89)
    for v in spec.get('vars', []):
        if v.get('mode') == 'if_missing' and v['name'].upper() in p.names():
            continue
        p.add_var(
            v['name'], v.get('type', 'BOOL'), v.get('comment', ''),
            v.get('init'), bool(v.get('retain')), addr=v.get('addr'),
        )

    for item in spec.get('import_fbs', []):
        path, folder = _unpack_import(item)
        p.import_fb(_resolve_path(path, base_dir), folder=folder)
    for item in spec.get('import_fcs', []):
        path, folder = _unpack_import(item)
        p.import_fc(_resolve_path(path, base_dir), folder=folder)
    for item in spec.get('import_subs', []):
        path, folder = _unpack_import(item)
        rp = _resolve_path(path, base_dir)
        if rp.upper().endswith('.ST'):
            p.import_st_sub(rp, folder=folder)
        else:
            p.import_ld_sub(rp, folder=folder)

    # 预登记全部 fbs / fcs 的接口签名，使得任意 FB/FC 之间可以互相调用与嵌套，不受 JSON 书写顺序限制
    fb_names_all = [e['Caption'] for e in p.man.entries() if e['FileType'] in ('45', '81')]
    for fb in spec.get('fbs', []):
        if fb['name'].upper() not in {x.upper() for x in fb_names_all}:
            fb_names_all.append(fb['name'])
    fb_vars_map = {}
    for fb in spec.get('fbs', []):
        vs = [Var(v['name'], v.get('type', 'BOOL'), v.get('usage', 'local'), v.get('init'),
                  v.get('comment', ''), struct_names=snames, enum_names=enames, fb_names=fb_names_all)
              for v in fb.get('vars', [])]
        fb_vars_map[fb['name'].upper()] = vs
        p._fb_rows[fb['name'].upper()] = [v.row() for v in vs]
    fc_vars_map = {}
    for fc in spec.get('fcs', []):
        vs = [Var(v['name'], v.get('type', 'BOOL'), v.get('usage', 'local'), v.get('init'),
                  v.get('comment', ''), struct_names=snames, enum_names=enames, fb_names=fb_names_all)
              for v in fc.get('vars', [])]
        fc_vars_map[fc['name'].upper()] = vs
        p._fb_rows[fc['name'].upper()] = [fc_row(v) for v in vs]
    # 预登记全部实例映射，使得 FB 体内也可以调用全局 FB 实例
    for ins in spec.get('instances', []):
        b.inst_fb[ins['name'].upper()] = ins['fb']

    # ---- 第二阶段：生成 FB / FC 程序体、实例表、子程序与主程序
    for fb in spec.get('fbs', []):
        vs = fb_vars_map[fb['name'].upper()]
        mode = fb.get('mode', 'add').lower()
        lang = fb.get('lang', 'ST' if 'code' in fb else 'LD').upper()
        if lang == 'ST':
            code = fb.get('code', '')
            code = '\r\n'.join(code) + '\r\n' if isinstance(code, list) else code
            if mode == 'replace':
                p.replace_st_fb(fb['name'], vs, code)
            elif mode == 'append':
                raise SpecError(f'ST 功能块 {fb["name"]} 不支持 mode=append')
            else:
                p.add_st_fb(fb['name'], vs, code, folder=fb.get('folder'))
        else:
            nets = b.networks(fb.get('networks', [])) if fb.get('networks') else [Network('', [])]
            if mode == 'replace':
                p.replace_fb(fb['name'], vs, nets, pad_to=fb.get('pad_to', 15))
            elif mode == 'append':
                p.append_ld(fb['name'] + '.FB', b.networks(fb.get('networks', [])))
            else:
                p.add_fb(fb['name'], vs, nets, pad_to=fb.get('pad_to', 15), folder=fb.get('folder'))

    for fc in spec.get('fcs', []):
        vs = fc_vars_map[fc['name'].upper()]
        mode = fc.get('mode', 'add').lower()
        lang = fc.get('lang', 'ST' if 'code' in fc else 'LD').upper()
        if lang == 'ST':
            code = fc.get('code', '')
            code = '\r\n'.join(code) + '\r\n' if isinstance(code, list) else code
            if mode == 'replace':
                p.replace_st_fc(fc['name'], vs, code)
            else:
                p.add_st_fc(fc['name'], vs, code, folder=fc.get('folder'))
        else:
            nets = b.networks(fc.get('networks', [])) if fc.get('networks') else [Network('', [])]
            if mode == 'replace':
                p.replace_fc(fc['name'], vs, nets, pad_to=fc.get('pad_to', 15))
            else:
                p.add_fc(fc['name'], vs, nets, pad_to=fc.get('pad_to', 15), folder=fc.get('folder'))

    for ins in spec.get('instances', []):
        if ins.get('mode') == 'if_missing' and ins['name'].upper() in p.names():
            continue
        p.add_instance(ins['name'], ins['fb'], members=ins.get('members', True), init=ins.get('init'))

    for s in spec.get('subs', []):
        typ = s.get('type', 'LD').upper()
        mode = s.get('mode', 'add').lower()
        folder = s.get('folder')
        if typ == 'LD':
            nets = b.networks(s.get('networks', []))
            if mode == 'replace':
                p.replace_ld_sub(s['name'], nets, pad_to=s.get('pad_to', 1))
            elif mode == 'append':
                p.append_ld(s['name'], nets)
            else:
                p.add_ld_sub(s['name'], nets, pad_to=s.get('pad_to', 1), folder=folder)
        elif typ == 'INT' and s.get('lang', 'ST' if 'code' in s else 'LD').upper() == 'ST' or typ == 'ST_INT':
            code = s['code']
            code = '\r\n'.join(code) + '\r\n' if isinstance(code, list) else code
            if mode == 'replace':
                p.replace_st_sub(s['name'], code)
            else:
                p.add_st_int(s['name'], code, folder=folder)
        elif typ == 'INT':
            nets = b.networks(s.get('networks', []))
            if mode == 'replace':
                p.replace_ld_sub(s['name'], nets, pad_to=s.get('pad_to', 1))
            elif mode == 'append':
                p.append_ld(s['name'], nets)
            else:
                p.add_int_sub(s['name'], nets, pad_to=s.get('pad_to', 1), folder=folder)
        elif typ == 'ST':
            code = s['code']
            code = '\r\n'.join(code) + '\r\n' if isinstance(code, list) else code
            if mode == 'replace':
                p.replace_st_sub(s['name'], code)
            else:
                p.add_st_sub(s['name'], code, folder=folder)
        else:
            raise SpecError(f'子程序类型只支持 LD / INT / ST / ST_INT: {s}')

    main_cfg = spec.get('main')
    if main_cfg:
        if main_cfg.get('lang', '').upper() == 'ST' or 'code' in main_cfg:
            code = main_cfg.get('code', '')
            code = '\r\n'.join(code) + '\r\n' if isinstance(code, list) else code
            p.replace_main_st(code)
        else:
            if main_cfg.get('networks'):
                p.replace_ld_sub('MAIN', b.networks(main_cfg['networks']), pad_to=main_cfg.get('pad_to', 1))
            if main_cfg.get('append_networks'):
                p.append_ld('MAIN', b.networks(main_cfg['append_networks']))

    sys_cfg = spec.get('sys_config')
    if sys_cfg:
        params = {k: v for k, v in sys_cfg.items() if k != 'com_ports'}
        p.set_sys_config(params=params or None, com_ports=sys_cfg.get('com_ports'))

    port_cfg = spec.get('port_config')
    if port_cfg:
        p.set_port_config(**port_cfg)

    dev_comments = spec.get('device_comments')
    if dev_comments:
        p.set_device_comments(dev_comments)

    watch_tbl = spec.get('watch_table')
    if watch_tbl:
        p.set_watch_table(watch_tbl)

    p.save(allow_double_coil=allow_double_coil)
    return p


def _is_safe_rebuild_target(dst):
    """允许覆盖：位于默认生成目录 GEN 下，或目标本身已是一个 AutoShop 工程目录(含 *.hcp/*.hcpBAK)。"""
    norm_dst = os.path.normcase(os.path.abspath(dst))
    norm_gen = os.path.normcase(os.path.abspath(GEN))
    if os.path.dirname(norm_dst) == norm_gen:
        return True
    if os.path.isdir(dst) and (glob.glob(os.path.join(dst, '*.hcp')) or glob.glob(os.path.join(dst, '*.hcpBAK'))):
        return True
    return False


def main():
    ap = argparse.ArgumentParser(description='按 JSON 需求生成或增量改造 AutoShop 工程')
    ap.add_argument('spec', help='需求 JSON 文件路径')
    ap.add_argument('--out', help='输出工程目录(默认 ..\\生成\\<工程名>)')
    ap.add_argument('--rebuild', action='store_true', help='目标工程目录已存在时先删除重建')
    ap.add_argument('--template', help='覆盖空模板目录(用于其他 PLC 机型)')
    ap.add_argument('--plc-model', help='覆盖目标 PLC 机型(如 H6UA8 / H5U / H5U-A8 / E511-40 / E321-40)')
    ap.add_argument('--base', help='基于已有工程目录做增量改造(原工程不动)')
    ap.add_argument('--allow-double-coil', action='store_true', help='允许双线圈仅作为警告而不阻断写盘')
    ap.add_argument('--real-compile', action='store_true', help='生成后自动调用原生无头 AutoShop 编译器实编验证')
    ns = ap.parse_args()

    spec_path = os.path.abspath(ns.spec)
    base_dir = os.path.dirname(spec_path)
    spec = json.load(open(spec_path, encoding='utf-8'))
    dst = os.path.abspath(ns.out) if ns.out else os.path.join(GEN, spec.get('name') or 'PROJ')
    if os.path.exists(dst):
        if not ns.rebuild:
            sys.exit(f'{dst} 已存在；要重新生成请加 --rebuild')
        if not _is_safe_rebuild_target(dst):
            sys.exit(f'--rebuild 仅允许覆盖 生成\\ 下或已包含 *.hcp 的工程目录，已拒绝: {dst}')
        try:
            shutil.rmtree(dst)
        except PermissionError as e:
            sys.exit(f'目标工程正在被其他程序(如 AutoShop)打开占用，无法覆盖:\n  {e}\n请先在 AutoShop 中关闭该工程，或使用 --out 生成到新目录。')
    import time as _time
    t0 = _time.perf_counter()
    try:
        p = build(
            spec, dst, base_dir=base_dir,
            template=ns.template, base_project=ns.base,
            allow_double_coil=ns.allow_double_coil,
            plc_model=ns.plc_model,
        )
    except (SpecError, ValueError, KeyError, AssertionError, FileNotFoundError, OSError) as e:
        shutil.rmtree(dst, ignore_errors=True)
        sys.exit(f'生成失败，没有留下任何文件:\n  {type(e).__name__}: {e}')
    t_gen_ms = (_time.perf_counter() - t0) * 1000
    for line in p.log:
        print('  ', line)
    warns = getattr(p, 'warnings', [])
    print(f'内部编译: 0 个错误, {len(warns)} 个警告 (离线生成+编译耗时 {t_gen_ms:.0f}ms)', *warns, sep='\n  ')
    print('整工程自检:', PJ.verify(dst) or '通过')
    if ns.real_compile:
        import autoshop_compile
        t1 = _time.perf_counter()
        rc = autoshop_compile.compile_project(dst, keep_compile=True)
        t_rc_ms = (_time.perf_counter() - t1) * 1000
        tag = 'PASS' if rc['ok'] else 'FAIL'
        stat_s = f'  {rc["stats"]}' if rc.get('stats') else ''
        print(f'真实无头编译: [{tag}] ({rc["plc_model"]}) errors={rc["error_count"]} warnings={rc["warning_count"]} compiled={len(rc["compiled_files"])} ({t_rc_ms:.0f}ms){stat_s}')
        for e in rc['errors']:
            print('  ERR', f'[{e.get("code")}]' if e.get('code') else '', e.get('message', ''))
        if not rc['ok']:
            sys.exit(1)
    print('请在 AutoShop 里打开:', p.hcp_path)


if __name__ == '__main__':
    main()
