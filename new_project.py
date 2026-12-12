r"""从零新建一个 AutoShop 工程（空工程：只有 MAIN，没有变量/功能块/实例/子程序）。

做法：以一个现成工程作"硬件模板"（H6UA8 的系统文件：Config.sdt、PortConfig.cfg、各 _SYS_*.svt、模块配置…
这些由机型决定，不是用户程序），拷出来，再
  * 清单(<工程名>.hcp)只留系统条目 + MAIN，计数器重置，历史只留一条"创建"
  * MAIN.LD 换成空梯形图；变量表.gvt 清空；功能块实例.fbi 清空；folder.txt / config.ini 复位
  * 不拷用户相关或可再生的文件：CrossTable.crs、steps.dat、userprog.prg、Output.prg、*.hcpp、变量表.csv、
    VarList.gdt、VarsInfo.vi、trace.tr、1.mon、Compile/Temp 目录、各种 BAK
然后返回 Project，后面照常 add_var / add_fb / add_ld_sub / append_ld ... / save()。
用法: python new_project.py <新工程目录> [工程名] [--template <模板工程目录>]
"""
import os
import re
import shutil
import sys
from xml.sax.saxutils import escape as _xml_escape

import autoshop_ld as L
import fb_model
import fbi_tool as F
import hcp_tool
import ld_vars as V
import project as PJ

HERE = os.path.dirname(os.path.abspath(__file__))
EMPTY_TEMPLATE = os.path.join(HERE, '模板', '空模板_H6UA8')
DEFAULT_TEMPLATE = EMPTY_TEMPLATE

# 清单里保留的系统条目(id)：创建工程时 AutoShop 一次性写入的 1..37 + 104/106(EIP.dat、TRIG.flib)
KEEP_MAX_ID = 37
KEEP_EXTRA = {104, 106}
SKIP_FILES = {'CrossTable.crs', 'steps.dat', 'userprog.prg', 'Output.prg', 'VarList.gdt', 'VarsInfo.vi', 'trace.tr',
              '1.mon', 'EtherCat.datBAK', 'EtherCat.tmp', 'varsinfo.foid', 'ReAllocVarsInfo.vi',
              'STsteps.dat', 'FBInstStep.dat', '变量表.csv', 'Output.sdt'}
SKIP_DIRS = {'Compile', 'Temp', 'STTemp', 'STSimTemp', 'Simulator', 'PLC', 'InteractiveFile'}


def _manifest_text(tpl_text, name, now):
    head = tpl_text[:tpl_text.index('<file id=')]
    files = re.findall(r'\t<file id="(\d+)">.*?</file>\r\n', tpl_text, re.S)
    blocks = [m.group(0) for m in re.finditer(r'\t<file id="(\d+)">.*?</file>\r\n', tpl_text, re.S)
              if int(m.group(1)) <= KEEP_MAX_ID or int(m.group(1)) in KEEP_EXTRA]
    blocks = [re.sub(r'(<(?:CreateTime|LastModifyTime)>).*?(</)', lambda m: m.group(1) + now + m.group(2), b)
              for b in blocks]
    ids = [int(re.search(r'id="(\d+)"', b).group(1)) for b in blocks]
    hist = ('\t<historycount>1</historycount>\r\n\t<historyversions>\r\n\t<v0>\r\n'
            f'\t<projname>{name}</projname>\r\n\t<asversion>AutoShop V4.10.0.0</asversion>\r\n'
            f'\t<date>{now}</date>\r\n\t<operate>创建</operate>\r\n\t<lasttime>{now}</lasttime></v0></historyversions>\r\n')
    head = re.sub(r'\t<historycount>.*?</historyversions>\r\n', lambda m: hist, head, flags=re.S)
    head = re.sub(r'<MaxFileID>\d+<', f'<MaxFileID>{max(ids) + 1}<', head)
    head = re.sub(r'<MaxSubID>\d+<', '<MaxSubID>0<', head)
    return head + ''.join(blocks) + '</project>\r\n'


def _find_hcp(tpl):
    files = os.listdir(tpl)
    hcps = [f for f in files if f.lower().endswith('.hcp')]
    if hcps:
        return hcps[0]
    baks = [f for f in files if f.lower().endswith('.hcpbak')]
    if baks:
        return baks[0]
    raise FileNotFoundError(f'模板目录 {tpl} 里找不到 *.hcp 或 *.hcpBAK')


def clone_empty(dst, name='NEWPROJ', template=EMPTY_TEMPLATE, drop_defaults=True, desc=None, plc_model=None, save_hcp=True):
    """模板是 AutoShop 自己新建保存的空工程(任意机型均可)：原样拷贝，
    只改 .hcp 文件名、历史里的工程名/描述和时间，若存在默认空 SBR_001/INT_001 则按需清理。"""
    if os.path.exists(dst):
        raise FileExistsError(f'{dst} 已存在，不覆盖')
    tpl = os.path.abspath(template)
    hcp = _find_hcp(tpl)
    now = hcp_tool.now_str()
    shutil.copytree(tpl, dst, ignore=shutil.ignore_patterns('*.hcp', '*.hcpBAK', '*.hcpp', 'Compile', 'Temp', 'STTemp', 'BackUP'))
    m = hcp_tool.Manifest.load(os.path.join(tpl, hcp))
    esc_name = _xml_escape(str(name))
    t = re.sub(r'<projname>.*?</projname>', lambda _x: f'<projname>{esc_name}</projname>', m.text)
    if desc is not None:
        esc_desc = _xml_escape(str(desc))
        t = re.sub(r'<ProjectDesc>.*?</ProjectDesc>', lambda _x: f'<ProjectDesc>{esc_desc}</ProjectDesc>', t)
    t = re.sub(r'(<(?:date|lasttime|CreateTime|LastModifyTime)>).*?(</)', lambda x: x.group(1) + now + x.group(2), t)
    if drop_defaults:       # 去掉 AutoShop 自带的空子程序/中断程序(若模板中存在)
        ft = os.path.join(dst, 'folder.txt')
        if os.path.exists(ft):
            with open(ft, 'rb') as fp:
                txt = fp.read().decode('gbk')
        else:
            txt = ''
        changed_ft = False
        for fn in ('SBR_001.LD', 'INT_001.LD'):
            pat = r'\t<file id="\d+">(?:(?!</file>).)*?<FileName>' + re.escape(fn) + r'</FileName>.*?</file>\r\n'
            t, n = re.subn(pat, '', t, flags=re.S | re.I)
            fp = os.path.join(dst, fn)
            if os.path.exists(fp):
                os.remove(fp)
            if n or ('\tFILE\t' + fn + '\r\n') in txt:
                txt = re.sub(r'\t+FILE\t' + re.escape(fn) + r'\r\n', '', txt, flags=re.I)
                changed_ft = True
        if changed_ft and os.path.exists(ft):
            with open(ft, 'wb') as fp:
                fp.write(txt.encode('gbk'))
    man_out = hcp_tool.Manifest(t)
    if plc_model:
        man_out.set_plc_model(plc_model)
    hcp_out = os.path.join(dst, name + '.hcp')
    if save_hcp:
        man_out.save(hcp_out)
    p = PJ.Project(dst, _manifest=man_out, _hcp_path=hcp_out)
    if not save_hcp:
        p._dirty['hcp'] = True
    return p


def new_project(dst, name='NEWPROJ', template=DEFAULT_TEMPLATE):
    if os.path.exists(dst):
        raise FileExistsError(f'{dst} 已存在，不覆盖')
    tpl = os.path.abspath(template)
    hcps = [f for f in os.listdir(tpl) if f.endswith('.hcp')] or [f for f in os.listdir(tpl) if f.endswith('.hcpBAK')]
    man_src = os.path.join(tpl, hcps[0])
    now = hcp_tool.now_str()
    os.makedirs(dst)
    # 1. 拷硬件/系统文件
    for f in sorted(os.listdir(tpl)):
        p = os.path.join(tpl, f)
        if os.path.isdir(p):
            if f in SKIP_DIRS:
                os.makedirs(os.path.join(dst, f))
            continue
        if f in SKIP_FILES or f.endswith(('.hcp', '.hcpBAK', '.hcpp', '.LD', '.FB', '.ST', '.BAK')):
            continue
        if f in ('变量表.gvt', '功能块实例.fbi', 'folder.txt', 'config.ini'):
            continue
        shutil.copy2(p, os.path.join(dst, f))
    # 2. 清单
    m = hcp_tool.Manifest.load(man_src)
    out = hcp_tool.Manifest(_manifest_text(m.text, name, now))
    out.save(os.path.join(dst, name + '.hcp'))
    # 2b. 空的符号表 / 交叉引用表：和 ElemBitComm.gdtx 同一个家族(头 + CLVT + u16 条目数 0)，直接用它的空模板
    empty = open(os.path.join(tpl, 'ElemBitComm.gdtx'), 'rb').read()
    assert empty.endswith(b'\x00\x00')
    for f in ('VarList.gdt', 'CrossTable.crs'):
        open(os.path.join(dst, f), 'wb').write(empty)
    # 3. MAIN.LD 空梯形图
    data, _ = fb_model.build_ld([], 15)
    open(os.path.join(dst, 'MAIN.LD'), 'wb').write(data)
    # 4. 变量表清空
    g = V.parse(open(os.path.join(tpl, PJ.GVT), 'rb').read())
    g['vars'] = []
    open(os.path.join(dst, PJ.GVT), 'wb').write(V.dump(g))
    # 5. 实例表清空(第二段"引用的实例成员"也清成 0 条)
    t = F.InstTable.parse(open(os.path.join(tpl, PJ.FBI), 'rb').read())
    t.records = []
    t.tail = t.tail[:F.HEAD_LEN] + b'\x00\x00\x00\x00'
    open(os.path.join(dst, PJ.FBI), 'wb').write(t.dump())
    # 6. folder.txt / config.ini
    open(os.path.join(dst, 'folder.txt'), 'wb').write('PROG\r\nROOT\r\n\tFILE\tMAIN.LD\r\nFB\r\nROOT\r\nFC\r\nROOT\r\n'.encode('gbk'))
    cfg = open(os.path.join(tpl, 'config.ini'), 'rb').read().decode('gbk')
    cfg = re.sub(r'(\[(?:FB|FUNC)_LVT_Heigth\]\r\n)(?:\d+=\d+\r\n)*', r'\1', cfg)
    open(os.path.join(dst, 'config.ini'), 'wb').write(cfg.encode('gbk'))
    return PJ.Project(dst)


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if a != '--template']
    tpl = DEFAULT_TEMPLATE
    if '--template' in sys.argv:
        tpl = sys.argv[sys.argv.index('--template') + 1]
        args.remove(tpl)
    p = clone_empty(args[0], args[1] if len(args) > 1 else 'NEWPROJ', tpl)
    print('已新建空工程:', p.root)
    print('清单条目', len(p.man.entries()), 'PROG:', p.folder.files('PROG'))
    errs, warns = p.compile()
    print('内部编译:', len(errs), '错误', len(warns), '警告', errs, warns)
    print('整工程自检:', PJ.verify(p.root) or '通过')
