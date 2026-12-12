"""AutoShop 工程清单 (*.hcp) 读写与登记新 POU。

*.hcp = 加密的 UTF-16LE XML(带 BOM FF FE)，见 hcp_crypt.py。换行 CRLF，缩进 TAB。
<project> 头部的计数器：
    MaxFileID  下一个可用的 <file id>（= 目前最大 id + 1）
    MaxSubID   子程序"默认名"计数器（AutoShop 每新建一个子程序 +1；新建 FB 不加）
<file> 条目（新建 LD 子程序 / FB / ST 子程序时 AutoShop 写的样子）：
    LD 子程序  FileType 1  ProgType 1  POUID = 子程序序号(0 起，已有最大 +1)  文件名 <Caption>.LD
    ST 子程序  FileType 80 ProgType 1  POUID = 子程序序号                     文件名 <Caption>.ST
    FB         FileType 45 ProgType 7  POUID -1                               文件名 <Caption>.FB
    Caption = Alias = 文件名去扩展名；CreateTime = LastModifyTime = 创建时间。
AutoShop 对用户输入的子程序名会自动加 'SBR_' 前缀(输入 SBR_新增 得到 SBR_SBR_新增)；这里直接用完整名字。
"""
import re
import time
from xml.sax.saxutils import escape as _xml_escape

import hcp_crypt as H

LD_SUB, ST_SUB, FB = (1, 1), (80, 1), (45, 7)        # (FileType, ProgType)
ST_MAIN = (80, 0)                                    # ST 主程序 MAIN.ST (FileType=80, ProgType=0, POUID=0)
ST_FB, ST_FC = (81, 7), (82, 8)                      # ST 语言功能块 .FB / 函数 .FC (AutoShop.exe 0x4206cf 开关表确认)
STRU = (31, 3)                                       # 结构体定义 .stru：POUID -1，不进 folder.txt
ENUM = (89, 3)                                       # 枚举定义 .enum：POUID -1，不进 folder.txt (AutoShop.exe 0x00420812 idx_table[86]=53 -> 86+3=89 确认)
FC = (46, 8)                                         # 函数 .FC：POUID -1，不加任何 Max* 计数器
INT_SUB = (1, 2)                                     # LD 中断子程序：POUID -1，计数器是 MaxIntID(不是 MaxSubID)
ST_INT = (80, 2)                                     # ST 中断子程序：FileType=80, ProgType=2, POUID=-1, 计数器是 MaxIntID
FIELDS = ['FileType', 'ProgType', 'Author', 'Caption', 'Alias', 'CreateTime', 'FileName', 'LastModifyTime',
          'FileDesc', 'POUID', 'Timer', 'Encrypted', 'SysSTFunc']

# 汇川商业机型名 -> AutoShop 内部 GCMModal / DLL 名（来源 AutoShop\xml\PlcSeriesModel.xml）
PLC_MODEL_ALIASES = {
    'EASY523': 'H6U',
    'EASY522': 'H6UA16',
    'EASY521': 'H6UA8',
    'EASY502': 'H6EA16',
    'EASY501': 'H6EA8',
    'EASY320': 'H6E',
    'EASY302': 'H6EP',
    'EASY301': 'H6ES',
    'EASY510-2416TN': 'E510-40',
    'EASY510-3624TN': 'E510-60',
    'EASY511-1812TNX': 'E511-30X',
    'EASY511-2416TP/TN': 'E511-40',
    'EASY511-2416TP': 'E511-40',
    'EASY511-2416TN': 'E511-40',
    'EASY511-3624TP/TN': 'E511-60',
    'EASY511-3624TP': 'E511-60',
    'EASY511-3624TN': 'E511-60',
    'EASY321-1812TPX/TNX': 'E321-30X',
    'EASY321-1812ERX': 'E321-30RX',
    'EASY321-2416TP/TN': 'E321-40',
    'EASY321-2416TP': 'E321-40',
    'EASY321-2416TN': 'E321-40',
    'EASY321-2416ER': 'E321-40R',
    'EASY321-3624TP/TN': 'E321-60',
    'EASY321-3624ER': 'E321-60R',
}


def resolve_plc_model(model):
    """将商业机型别名(如 Easy521 / Easy522 / Easy523 / Easy320)规范化为 AutoShop 内部机型代号(如 H6UA8)。"""
    m = str(model).strip()
    if not m:
        raise ValueError('PLC 机型名不能为空')
    return PLC_MODEL_ALIASES.get(m.upper(), m)

_RE_FILE = re.compile(r'<file id="(\d+)">(.*?)</file>', re.S)
_RE_FIELDS = [(k, re.compile(r'<%s>(.*?)</%s>' % (k, k), re.S)) for k in FIELDS]
_RE_TOP_CACHE = {}
_RE_SET_TOP_CACHE = {}


def _re_top(tag):
    r = _RE_TOP_CACHE.get(tag)
    if r is None:
        r = re.compile(r'<%s>(.*?)</%s>' % (tag, tag), re.S)
        _RE_TOP_CACHE[tag] = r
    return r


def _re_set_top(tag):
    r = _RE_SET_TOP_CACHE.get(tag)
    if r is None:
        r = re.compile(r'(<%s>).*?(</%s>)' % (tag, tag), re.S)
        _RE_SET_TOP_CACHE[tag] = r
    return r


def now_str(t=None):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))


class Manifest:
    def __init__(self, text):
        self._text = text
        self._entries_cache = None
        self._entries_by_file = None

    @property
    def text(self):
        return self._text

    @text.setter
    def text(self, val):
        self._text = val
        self._entries_cache = None
        self._entries_by_file = None

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            raw = f.read()
        dec = H.decrypt(raw)
        assert dec[:2] == b'\xff\xfe', '清单解密后应以 UTF-16LE BOM 开头'
        return cls(dec.decode('utf-16'))

    def to_bytes(self):
        return H.encrypt(b'\xff\xfe' + self.text.encode('utf-16-le'))

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self.to_bytes())

    # ---- 头部计数器
    def _head_end(self):
        i = self.text.find('<file id=')
        return i if i >= 0 else len(self.text)

    def top(self, tag):
        m = _re_top(tag).search(self._text, 0, self._head_end())
        return m.group(1) if m else None

    def set_top(self, tag, value):
        he = self._head_end()
        head, rest = self._text[:he], self._text[he:]
        val_s = str(value)
        head, n = _re_set_top(tag).subn(lambda m: m.group(1) + val_s + m.group(2), head, count=1)
        assert n == 1, tag
        self._text = head + rest

    def set_plc_model(self, model, hw_file=None):
        """切换目标 PLC 机型与硬件定义 DLL（支持 H6UA8/H5U/E511-40 及商业别名如 Easy521/Easy522/Easy523）。"""
        m = resolve_plc_model(model)
        hw = hw_file or (m if m.lower().endswith('.dll') else m + '.dll')
        self.set_top('GCMModal', _xml_escape(m))
        self.set_top('HardwareFile', _xml_escape(hw))

    def _ensure_entries(self):
        if self._entries_cache is None:
            out = []
            by_file = {}
            for m in _RE_FILE.finditer(self._text):
                body = m.group(2)
                d = {'id': int(m.group(1))}
                for k, rx in _RE_FIELDS:
                    mm = rx.search(body)
                    d[k] = mm.group(1) if mm else ''
                out.append(d)
                fn_up = d['FileName'].upper()
                if fn_up and fn_up not in by_file:
                    by_file[fn_up] = d
            self._entries_cache = out
            self._entries_by_file = by_file

    def entries(self):
        self._ensure_entries()
        return list(self._entries_cache)

    def find(self, filename):
        self._ensure_entries()
        return self._entries_by_file.get(filename.upper())

    def next_pouid(self):
        """下一个子程序序号：已有 ProgType=1 条目的最大 POUID + 1。"""
        ids = [int(e['POUID']) for e in self.entries() if e['ProgType'] == '1']
        return max(ids) + 1 if ids else 0

    def add_file(self, kind, caption, ext='', pouid=None, now=None, alias=None, filename=None, allow_dup=False,
                 author='', desc=''):
        """登记一个新 POU，返回条目 id。kind 取 LD_SUB / ST_SUB / FB / FC / INT_SUB / STRU。"""
        ftype, ptype = kind
        filename = filename or caption + ext
        if not allow_dup and self.find(filename) is not None:
            raise ValueError(f'清单里已有 {filename}')
        now = now or now_str()
        fid = int(self.top('MaxFileID'))
        if pouid is None:
            pouid = self.next_pouid() if ptype == 1 else -1      # 中断(2)和 FB(7)都是 -1
        vals = {
            'FileType': ftype, 'ProgType': ptype, 'Author': _xml_escape(str(author)),
            'Caption': _xml_escape(str(caption)), 'Alias': _xml_escape(str(alias or caption)),
            'CreateTime': now, 'FileName': _xml_escape(str(filename)), 'LastModifyTime': now,
            'FileDesc': _xml_escape(str(desc)), 'POUID': pouid,
            'Timer': 0, 'Encrypted': 0, 'SysSTFunc': 0,
        }
        blk = f'\t<file id="{fid}">\r\n' + ''.join(f'\t\t<{k}>{vals[k]}</{k}>\r\n' for k in FIELDS) + '\t</file>\r\n'
        i = self._text.rindex('</project>')
        self._text = self._text[:i] + blk + self._text[i:]
        if self._entries_cache is not None:
            ent = {'id': fid}
            for k in FIELDS:
                ent[k] = str(vals[k])
            self._entries_cache.append(ent)
            fn_up = ent['FileName'].upper()
            if fn_up and fn_up not in self._entries_by_file:
                self._entries_by_file[fn_up] = ent
        self.set_top('MaxFileID', fid + 1)
        if kind in (LD_SUB, ST_SUB) and self.top('MaxSubID') is not None:
            self.set_top('MaxSubID', int(self.top('MaxSubID')) + 1)
        elif kind in (INT_SUB, ST_INT) and self.top('MaxIntID') is not None:
            self.set_top('MaxIntID', int(self.top('MaxIntID')) + 1)
        return fid

    def remove_file(self, filename):
        """按文件名(忽略大小写)从清单中移除条目，返回移除的条目字典或 None。"""
        ent = self.find(filename)
        if ent is None:
            return None
        pat = r'\t<file id="' + str(ent['id']) + r'">.*?</file>\r\n'
        self.text, n = re.subn(pat, '', self.text, count=1, flags=re.S)
        return ent if n else None

    def touch(self, now=None):
        """更新最后一个历史版本的 <lasttime>（AutoShop 每次保存都会改）。"""
        now = now or now_str()
        i = self.text.rfind('<lasttime>')
        if i >= 0:
            j = self.text.index('</lasttime>', i)
            self.text = self.text[:i] + '<lasttime>' + now + self.text[j:]


if __name__ == '__main__':
    import sys
    m = Manifest.load(sys.argv[1])
    print('MaxFileID', m.top('MaxFileID'), 'MaxSubID', m.top('MaxSubID'), '条目', len(m.entries()))
    for e in m.entries():
        print(e['id'], e['FileType'], e['ProgType'], e['Caption'], e['FileName'], e['POUID'])
