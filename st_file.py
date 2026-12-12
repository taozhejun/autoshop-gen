"""AutoShop ST 程序文件 (.ST) 读写。

AutoShop 保存过的 ST = CBaseData 头(135 字节, 版本串 '2.4', fsv '5.03') + CLVT 列表(同梯形图)
                     + CString 源码(GBK) + u32 0。
新建但未编辑的空 ST 是 125 字节短头(版本 '2.0') + 源码 '\\n\\n\\t'，AutoShop 保存后才变成上面的形式。
源码里的换行：AutoShop 自带的空模板用 '\\n'，编辑器是 Scintilla(SciLexer.dll)，'\\n' 与 '\\r\\n' 都能显示。
"""
import copy

import autoshop_ld as L
import ld_template as T


def _b(s):
    return L.gbk_bytes(s, allow_replace=True)


def build_st(code, eol='\n'):
    """源码文本 -> ST 文件字节。eol 为目标换行符('\\n' 或 '\\r\\n')，源码里已有的换行会先归一。"""
    if isinstance(code, str):
        code = code.replace('\r\n', '\n').replace('\r', '\n')
        if eol != '\n':
            code = code.replace('\n', eol)
    h = L.read_header(L.Reader(T.HEADER))
    h['ver'] = b'2.4\x00\x00'
    w, cm = L.Writer(), L.ClassMap()
    L.write_header(w, h)
    L.write_lvt(w, cm, copy.deepcopy(T.LVT))
    w.cstr(_b(code))
    w.u32(0)
    return w.bytes()


def parse_st(data):
    """ST 文件字节 -> {'ver','code'(bytes),'short_header'(bool)}。支持 125 字节短头(空模板)与 135 字节完整头。"""
    r = L.Reader(data)
    ver = data[20:25]
    short = ver.rstrip(b'\x00') == b'2.0'
    if short:
        r.raw(125)
    else:
        L.read_header(r)
    L.read_lvt(r, L.ClassMap())
    code = r.cstr()
    tail = r.raw(len(data) - r.p)
    return {'ver': ver, 'short_header': short, 'code': code, 'tail': tail}


if __name__ == '__main__':
    import sys
    for p in sys.argv[1:]:
        f = parse_st(open(p, 'rb').read())
        print(p, f['ver'], 'short' if f['short_header'] else 'full', repr(f['code'].decode('gbk')), f['tail'].hex())
