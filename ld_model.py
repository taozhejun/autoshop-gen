"""梯形图语义层：网格 + 节点模型、构建器、校验器。

已在 12 个真实文件上验证的结构规则（见 selftest.py）：
  * 元素 id = 行*100+列，容器键 == id。
  * 梯形图是格点图：元素 (r,c) 的左端点 = 格点 (r,c)，右端点 = 格点 (r,c+1)；
    相邻元素共用端点，故同一行相邻两格天然同节点。
  * 元素占 w28 列宽（w28=Σceil(len(token)/13)），下一个元素列 = 本列 + w28；右端点 = (r, 列+w28)。
  * f72 = 1 当且仅当左端节点在更低的行上还有端点（元素在左端向下画竖线）。
  * 并联/汇合用"节点"表示：同一个节点的各格点在同一列 x 上，行号每隔 2 一格；
    节点内部各行（不含最上/最下行）若该格 (r,x) 为空，放一个竖线 VLine(8)。
  * 左母线 = 节点 0，第 0 列元素 L=0（以并联开头的梯级，各分支首元素都在第 0 列，AutoShop 保存后也是这样）。
  * 网络标题 = 类型 11 元素，id=行*100，文本=标题，w60=网络序号(1 起)；
    网络内梯级从 网络行+1 起，每占一"行槽"2 行；下一个网络行 = max(已用最大行, 网络行+1)+2。
  * w28(元素宽度) = Σ ceil(len(token)/13)；NET 固定 12。
  * 连接器按节点号排序，a = 左端为该节点的元素(不含 V/NET)，b = 右端为该节点的元素。
  * arr1 = 所有网络起始行；arr2 = 各梯级的首行(并联分支的后续首元素不计)，FB 文件为空；真实 MAIN.LD 里有 6 个母线元素不在 arr2 中；t244 = 最大节点号+1；t256=0；t252=255。
未知（用默认值）：f72 标志(0/1)，尾表的编译序号(用 0xFFFFFFFF = 未编译)。
"""
import copy

import autoshop_ld as L

# 元素类型号
NO, NC, UP, DN, STEP, INST, OUT, H, V, INV, CMP, NET, MEP, MEF, BLK, FB, FC = range(17)
NOT_COMPILED = 0xFFFFFFFF
DEFAULT_TITLE = '网络注释'.encode('gbk')


def w28_of(text):
    toks = text.split()
    return sum(-(-len(t) // 13) for t in toks) if toks else 1


def _b(s, allow_replace=False):
    return L.gbk_bytes(s, allow_replace=allow_replace)


def make_element(etype, text=b'', row=0, col=0, **kw):
    """生成一个元素字典，节点号(f48/f52)与 id 在装配时填。"""
    text = _b(text)
    e = {
        'type': etype, 'ref': 0, 'f8': col, 'f4': row, 'w60': 0, 'id': 0,
        'f68': 0, 'f72': 0, 'f56': 0, 'f48': 0, 'f52': 0,
        'w28': 1, 'text': text, 'f32': etype, 'w30': 2, 'plist': [], 'key': 0,
    }
    if etype in (NO, NC, UP, DN, OUT, STEP, INST, CMP, MEP, MEF, INV):
        e['w28'] = w28_of(text)
    if etype == NET:
        e['w28'] = 12
        e['w30'] = 1
    e.update(kw)
    return e


def rx(e):
    """元素右端点所在列 = 列 + 宽度(w28)；V/NET 不参与。"""
    return e['f8'] + (1 if e['type'] in (H, V) else e['w28'])


# ---------------------------------------------------------------- 逻辑表达式
class Leaf:
    def __init__(self, etype, text):
        self.etype, self.text = etype, _b(text)


class And:
    def __init__(self, *items):
        self.items = list(items)


class Or:
    def __init__(self, *items):
        self.items = list(items)


def C(x):
    return Leaf(NO, x)      # 常开


def N(x):
    return Leaf(NC, x)      # 常闭


def P(x):
    return Leaf(UP, x)      # 上升沿


def F(x):
    return Leaf(DN, x)      # 下降沿


def CMPC(x):
    return Leaf(CMP, x)     # 比较接点，如 'FLDD> D0 D10'


def INVC():
    return Leaf(INV, b'')   # 能流取反


def MEPC():
    return Leaf(MEP, b'')   # 能流上升沿


def MEFC():
    return Leaf(MEF, b'')   # 能流下降沿


class Branch:
    """梯级输出侧的子条件分支：挂在公共前缀条件之后，先经过本分支 logic，再驱动本分支 outputs。"""

    def __init__(self, logic, outputs):
        self.logic = logic
        self.outputs = list(outputs)


class Rung:
    """logic: And/Or/Leaf/None；outputs: [Leaf(OUT/INST/BlockLeaf) | Branch]"""

    def __init__(self, logic, outputs):
        self.logic = logic
        self.outputs = list(outputs)


def OUTC(x):
    return Leaf(OUT, x)


def INSTR(x):
    return Leaf(INST, x)    # 如 'SET M0'、'MOV K1 D0'、'DEMOV D0 D2'


def block_w30(nin, nout):
    """功能块高度(行数)：2*ceil(max(进,出)/2)+2，已在 12 个真实文件的 29 种组合上验证。"""
    m = max(nin, nout, 1)
    return 2 * (-(-m // 2)) + 2


def block_w28(etype, fname, ins, outs, inst=None):
    """功能块宽度(列数)：综合输入/输出变量名与块名长度，避免长变量名裁切。"""
    longest = max([len(_b(x)) for x in list(ins) + list(outs)] + ([len(_b(inst))] if inst else []) + [0])
    if etype == BLK and _b(fname) in (b'TONR', b'TOFR', b'TACR'):
        return 3 + (longest > 14)
    if etype == FC:
        return 4 + (longest >= 20)
    return 5 + (longest >= 20)


class BlockLeaf(Leaf):
    """功能块(BLK, 如 TONR / MC_* / TCP_*)或功能块调用(FB, CALL_FB)，只能做梯级输出。

    ins/outs: 与引脚一一对应的变量，'-' 表示未接；in_pins/out_pins: 引脚名；
    enable: 使能引脚名(梯级能流接入处，BLK 用，如 'IN'/'Execute'/'Enable')；inst: FB 的实例名。
    """

    def __init__(self, etype, fname, ins, outs, in_pins, out_pins, enable=b'', inst=None, w28=None, inout=()):
        if len(ins) != len(in_pins) or len(outs) != len(out_pins):
            raise ValueError(f'{fname} 引脚数不匹配: 入参 {len(ins)}/{len(in_pins)}, 出参 {len(outs)}/{len(out_pins)}')
        self.etype = etype
        self.fname = _b(fname)
        self.args = [_b(x) for x in list(ins) + list(outs)]
        io = {_b(x) for x in inout}                          # VAR_IN_OUT 引脚：标记 |1|2(真实 MAIN 里验证过)
        self.pins = [_b(p) + (b'|1|2' if _b(p) in io else b'|1|0') for p in in_pins] + [_b(p) + b'|1|1' for p in out_pins]
        self.nin, self.nout = len(in_pins), len(out_pins)
        self.enable = _b(enable) if enable else (b'???' if etype in (FB, FC) else b'')
        self.inst = _b(inst) if inst is not None else None
        head = ([b'CALL_FB', self.fname, self.inst] if etype == FB else [b'CALL_FC', self.fname] if etype == FC
                else [self.fname])
        self.text = b' '.join(head + self.args)
        self.w28 = w28 or block_w28(etype, self.fname, ins, outs, inst=inst)

    def element(self, r, c):
        blk = {'ver': b'0.01', 'name': self.enable}
        if self.etype == FB:
            blk['inst'] = self.inst
        blk.update(w80=self.nin, w82=self.nout, params=[self.fname] + self.args + self.pins)
        return make_element(self.etype, self.text, r, c, w28=self.w28,
                            w30=block_w30(self.nin, self.nout), blk=blk)


def TON(var, preset, rst='-', et='-'):
    """TONR 定时器：TONR K<preset> <rst> <var> <et>（var=定时位 Q，preset 如 'K1000'）。"""
    return BlockLeaf(BLK, 'TONR', [preset, rst], [var, et], ['PT', 'R'], ['Q', 'ET'], enable='IN')


class Network:
    def __init__(self, title=None, rungs=()):
        self.title = _b(title, allow_replace=True) if title else DEFAULT_TITLE
        self.rungs = list(rungs)


# ---------------------------------------------------------------- 版面
class _UF:
    def __init__(self):
        self.p = {}

    def find(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


class _Blk:
    def __init__(self, W, hs, entries, exits):
        self.W, self.hs, self.entries, self.exits = W, hs, entries, exits


class Layout:
    """把一个网络的梯级摆到格点上。cells: {(r,c): element}；uf: 格点并查集。"""

    def __init__(self):
        self.cells = {}
        self.uf = _UF()

    def put(self, e):
        k = (e['f4'], e['f8'])
        assert k not in self.cells, f"格 {k} 重复"
        self.cells[k] = e
        self.maxrow = max(getattr(self, 'maxrow', 0), e['f4'] + (max(e['w30'] - 2, 0) if e['type'] in (BLK, FB, FC) else 0))

    def leaf(self, lf, r, c):
        e = lf.element(r, c) if isinstance(lf, BlockLeaf) else make_element(lf.etype, lf.text, r, c)
        self.put(e)
        w = rx(e) - c
        return _Blk(w, 1, [(r, c)], [(r, c + w)])

    def place(self, x, r, c):
        if isinstance(x, Leaf):
            return self.leaf(x, r, c)
        if isinstance(x, And):
            return self.place_and(x.items, r, c)
        if isinstance(x, Or):
            return self.place_or(x.items, r, c)
        raise TypeError(x)

    def join(self, a_exits, b_entries):
        pts = list(a_exits) + list(b_entries)
        for p in pts[1:]:
            self.uf.union(pts[0], p)

    def place_and(self, items, r, c):
        cur = c
        prev = None
        hs = 1
        entries = None
        for it in items:
            b = self.place(it, r, cur)
            if prev is not None:
                self.join(prev.exits, b.entries)
            else:
                entries = b.entries
            cur += b.W
            hs = max(hs, b.hs)
            prev = b
        return _Blk(cur - c, hs, entries, prev.exits)

    def place_or(self, items, r, c):
        blks, off = [], 0
        for it in items:
            b = self.place(it, r + 2 * off, c)
            off += b.hs
            blks.append(b)
        W = max(b.W for b in blks)
        entries, exits = [], []
        for b in blks:
            ex = b.exits[0][1]
            if ex < c + W:
                # 若子块本身是已汇合的 Or(多个出口同列且同节点)，只需从最顶行拉一条横线到 c + W，避免冗余并行横线
                er = min(r_ for r_, _ in b.exits)
                for xx in range(ex, c + W):
                    self.put(make_element(H, b'', er, xx))
                exits.append((er, c + W))
            else:
                exits.extend(b.exits)
            entries += b.entries
        self.join(entries[:1], entries[1:])
        self.join(exits[:1], exits[1:])
        return _Blk(W, off, entries, exits)

    def place_outputs(self, outputs, r0, c):
        """摆放输出列表(支持 Leaf/BlockLeaf 与带独立条件的 Branch)，返回 (入口格点列表, 占用的最大行)。"""
        entries = []
        rr = r0
        end_row = r0
        for o in outputs:
            if isinstance(o, Branch):
                if o.logic is not None:
                    b = self.place(o.logic, rr, c)
                    entries.extend(b.entries)
                    sub_entries, sub_end = self.place_outputs(o.outputs, rr, c + b.W)
                    if sub_entries:
                        self.join(b.exits, sub_entries)
                    branch_bottom = max(rr + 2 * (b.hs - 1), sub_end)
                else:
                    sub_entries, branch_bottom = self.place_outputs(o.outputs, rr, c)
                    entries.extend(sub_entries)
                end_row = max(end_row, branch_bottom)
                rr = branch_bottom + 2
            else:
                e = o.element(rr, c) if isinstance(o, BlockLeaf) else make_element(o.etype, o.text, rr, c)
                self.put(e)
                entries.append((rr, c))
                h = max(2, e['w30']) if e['type'] in (BLK, FB, FC) else 2
                end_row = max(end_row, rr + h - 2)
                rr += h
        return entries, end_row

    def place_rung(self, rung, r0):
        """返回该梯级占用的最大行。

        对功能块/伺服指令(BlockLeaf)与子程序调用(CALL)自动在触点与块之间补齐横线(H)，
        避免左侧长引脚变量名压住左母线或触点，并使整页功能块左边缘整齐对齐。
        """
        c = 0
        exits = None
        rung_max = r0
        self.uf.heads = getattr(self.uf, 'heads', [])
        self.uf.heads.append(r0)
        if rung.logic is not None:
            b = self.place(rung.logic, r0, 0)
            c, exits = b.W, b.exits
            rung_max = max(rung_max, r0 + 2 * (b.hs - 1))

        # 为功能块/伺服块(BlockLeaf)与 CALL 指令预留左侧引脚呼吸空间并统一对齐列
        if exits is not None and rung.outputs:
            min_col = 0
            blks = [o for o in rung.outputs if isinstance(o, BlockLeaf)]
            if blks:
                max_in = max((len(a) for o in blks for a in o.args[:o.nin]), default=0)
                is_big = any(o.etype in (FB, FC) or o.fname.upper().startswith(b'MC_') or o.nin >= 3 for o in blks)
                min_col = 4 if (is_big or max_in >= 10) else 3
            elif any(isinstance(o, Leaf) and o.etype == INST and o.text.upper().startswith(b'CALL ') for o in rung.outputs):
                min_col = 2
            if c < min_col:
                er = min(r_ for r_, _ in exits)
                for xx in range(c, min_col):
                    self.put(make_element(H, b'', er, xx))
                self.join(exits, [(er, c)])
                exits = [(er, min_col)]
                c = min_col

        outs, out_end = self.place_outputs(rung.outputs, r0, c)
        rung_max = max(rung_max, out_end)
        if exits is not None and outs:
            self.join(exits, outs)
        self.maxrow = max(getattr(self, 'maxrow', 0), rung_max)
        return rung_max


def _fill_verticals(cells, uf):
    """节点在同一列 x(非左母线) 上跨越的内部各行(不含最上、最下行)，若该格为空则补 V。"""
    groups = {}
    pts = set(uf.p)
    for (r, c), e in cells.items():
        if e['type'] in (V, NET):
            continue
        pts.add((r, c))
        pts.add((r, rx(e)))
    for p in pts:
        groups.setdefault(uf.find(p), set()).add(p)
    for g in groups.values():
        if len(g) < 2:
            continue
        byx = {}
        for r, x in g:
            byx.setdefault(x, set()).add(r)
        for x, rows in byx.items():
            if x == 0:                      # 左母线(节点 0)本身就是竖线，真实 AutoShop 文件从不在第 0 列放 V
                continue
            lo, hi = min(rows), max(rows)
            for r in range(lo + 2, hi, 2):
                e = cells.get((r, x))
                if e is None:
                    cells[(r, x)] = make_element(V, b'', r, x)
                elif e['type'] != V and r not in rows:
                    raise ValueError(f"竖线位置 {(r, x)} 被其他元素占用，版面冲突")
    return groups


# ---------------------------------------------------------------- 装配
def assemble(base, networks, pad_to=15, is_fb=False):
    """base: 模板梯形图段(取 header/lvt)；networks: [(title, cells, uf)]；返回新梯形图段。

    cells: {(r,c): element}（含 NET 之外的所有元素，V 已补）；uf 为格点并查集。
    """
    lad = {'header': copy.deepcopy(base['header']), 'lvt': copy.deepcopy(base['lvt'])}
    elements, arr1, arr2 = [], [], []
    node_of = {}                     # (net_idx,(r,x)) -> id
    next_node = [1]

    def nid(net, uf, pt, rail_ok):
        if rail_ok and pt[1] == 0:
            return 0
        key = (net, uf.find(pt))
        if key not in node_of:
            node_of[key] = next_node[0]
            next_node[0] += 1
        return node_of[key]

    for ni, (netrow, title, cells, uf) in enumerate(networks):
        net = make_element(NET, title, netrow, 0, w60=ni + 1)
        els = [net]
        for (r, c) in sorted(cells):
            e = cells[(r, c)]
            if e['type'] not in (V, NET):
                e['f48'] = nid(ni, uf, (r, c), True)
                e['f52'] = nid(ni, uf, (r, rx(e)), True)
            els.append(e)
        # f72 = 1 当且仅当左端节点在更低的行上还有端点（该元素在左端向下画竖线）
        rows_of = {}
        for e in els:
            if e['type'] in (V, NET):
                continue
            rows_of.setdefault(e['f48'], []).append(e['f4'])
            rows_of.setdefault(e['f52'], []).append(e['f4'])
        for e in els:
            if e['type'] in (V, NET):
                continue
            n = e['f48']
            e['f72'] = int(n != 0 and any(r > e['f4'] for r in rows_of[n]))
            e['id'] = e['key'] = e['f4'] * 100 + e['f8']
        net['id'] = net['key'] = net['f4'] * 100
        for e in els:
            e['id'] = e['key'] = e['f4'] * 100 + e['f8']
        elements += els
        arr1.append(netrow)
        heads = getattr(uf, 'heads', None)
        arr2 += heads if heads is not None else [e['f4'] for e in els if e['type'] not in (V, NET) and e['f48'] == 0]
    elements.sort(key=lambda e: e['id'])
    lad['elements'] = elements

    conns = {0: {'ref': 0, 'f24': 0, 'a': [], 'b': []}}
    for e in elements:
        if e['type'] in (V, NET):
            continue
        for fld, side in (('f48', 'a'), ('f52', 'b')):
            n = e[fld]
            conns.setdefault(n, {'ref': 0, 'f24': n, 'a': [], 'b': []})[side].append(e['id'])
    lad['conns'] = [conns[n] for n in sorted(conns)]
    lad['t256'] = 0
    lad['t252'] = 255
    lad['t244'] = max(conns) + 1
    lad['arr1'] = arr1
    lad['arr2'] = [] if is_fb else sorted(arr2)
    lad['tail'] = [(e['id'], NOT_COMPILED) for e in elements]
    return lad


def build(base, networks, pad_to=15, is_fb=False):
    """networks: [Network]；返回梯形图段 dict（可交给 autoshop_ld.dump）。"""
    nets, netrow = [], 0
    for n in networks:
        lay = Layout()
        r0 = netrow + 1
        last = netrow
        for rg in n.rungs:
            last = lay.place_rung(rg, r0)
            has_blk = any(isinstance(o, BlockLeaf) for o in rg.outputs)
            r0 = last + (4 if has_blk else 2)
        _fill_verticals(lay.cells, lay.uf)
        if lay.cells:
            last = max(max(r for r, _ in lay.cells), getattr(lay, 'maxrow', 0))
        nets.append((netrow, n.title, lay.cells, lay.uf))
        netrow = max(last, netrow + 1) + 2
    while len(nets) < pad_to:
        nets.append((netrow, DEFAULT_TITLE, {}, _UF()))
        netrow += 3
    return assemble(base, nets, pad_to, is_fb)


def append(lad, networks, is_fb=False):
    """在已有梯形图段(例如真实的 MAIN.LD 或 .FB/.FC)末尾追加网络，原有内容一字不动。返回新段(深拷贝)。

    新网络排在已用最大行之后；节点号从已有最大节点号+1 起；网络序号接着已有的往下排；
    尾表里新元素记为"未编译"，t244 取 max(原值, 新最大节点号+1)；arr1/arr2 合并(FB/FC 保持 arr2 为空)。
    """
    lad = copy.deepcopy(lad)
    els = lad['elements']
    netrow = max([
        e['f4'] + (max(e['w30'] - 2, 0) if e['type'] in (BLK, FB, FC) else (1 if e['type'] == NET else 0))
        for e in els
    ] + [-2]) + 2
    nets = []
    for n in networks:
        lay = Layout()
        r0, last = netrow + 1, netrow
        for rg in n.rungs:
            last = lay.place_rung(rg, r0)
            has_blk = any(isinstance(o, BlockLeaf) for o in rg.outputs)
            r0 = last + (4 if has_blk else 2)
        _fill_verticals(lay.cells, lay.uf)
        if lay.cells:
            last = max(max(r for r, _ in lay.cells), getattr(lay, 'maxrow', 0))
        nets.append((netrow, n.title, lay.cells, lay.uf))
        netrow = max(last, netrow + 1) + 2
    new = assemble(lad, nets, 0, is_fb=is_fb)
    off = max((c['f24'] for c in lad['conns']), default=0)          # 新节点号 1.. -> off+1..
    nnet = sum(1 for e in els if e['type'] == NET)
    for e in new['elements']:
        if e['type'] == NET:
            e['w60'] += nnet
        elif e['type'] != V:
            e['f48'] += off if e['f48'] else 0
            e['f52'] += off if e['f52'] else 0
    ids = {e['id'] for e in els}
    if ids & {e['id'] for e in new['elements']}:
        raise ValueError('追加的元素 id 与已有元素冲突')
    if not lad['conns']:
        lad['conns'].append({'ref': 0, 'f24': 0, 'a': [], 'b': []})
    for c in new['conns']:
        if c['f24'] == 0:
            lad['conns'][0]['a'] += c['a']
            lad['conns'][0]['b'] += c['b']
        else:
            c['f24'] += off
            lad['conns'].append(c)
    lad['conns'].sort(key=lambda c: c['f24'])
    lad['elements'] = sorted(els + new['elements'], key=lambda e: e['id'])
    lad['tail'] = lad['tail'] + new['tail']
    lad['arr1'] = lad['arr1'] + new['arr1']
    if not is_fb and (lad['arr2'] or new['arr2']):
        lad['arr2'] = sorted(lad['arr2'] + new['arr2'])
    lad['t244'] = max(lad['t244'], max(c['f24'] for c in lad['conns']) + 1)
    return lad


# ---------------------------------------------------------------- 校验
def validate(lad):
    """检查梯形图段的结构不变式，返回问题列表（空 = 通过）。"""
    errs = []
    els = lad['elements']
    byid = {}
    for e in els:
        if e['key'] != e['id']:
            errs.append(f"key!=id {e['id']}")
        if e['id'] != e['f4'] * 100 + e['f8']:
            errs.append(f"id!=row*100+col {e['id']}")
        if e['id'] in byid:
            errs.append(f"重复 id {e['id']}")
        byid[e['id']] = e
    if {i for i, _ in lad['tail']} != set(byid):
        errs.append('尾表与元素 id 集合不一致')
    nodes = {}
    for c in lad['conns']:
        nodes[c['f24']] = c
    for e in els:
        if e['type'] in (V, NET):
            continue
        for fld, side in (('f48', 'a'), ('f52', 'b')):
            n = e[fld]
            if n not in nodes or e['id'] not in nodes[n][side]:
                errs.append(f"元素 {e['id']} 的 {fld}={n} 在连接器里找不到")
    for n, c in nodes.items():
        for side, fld in (('a', 'f48'), ('b', 'f52')):
            for i in c[side]:
                if i not in byid or byid[i][fld] != n:
                    errs.append(f"连接器 {n} 的 {side} 含 {i} 但元素不指向它")
    if lad['t244'] < max(nodes) + 1:
        errs.append('t244 < 最大节点号+1')
    nets = sorted(e['f4'] for e in els if e['type'] == NET)
    if lad['arr1'] != nets:
        errs.append('arr1 != 网络起始行')
    cells = {(e['f4'], e['f8']) for e in els}
    for e in els:
        if e['type'] == V:
            continue
    return errs


def template_base():
    """内置模板（文件头 + CLVT 列表），不依赖任何工程文件。"""
    import io
    import autoshop_ld as L
    import ld_template as T
    h = L.read_header(L.Reader(T.HEADER))
    return {'header': h, 'lvt': copy.deepcopy(T.LVT)}
