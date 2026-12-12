r"""内部编译：生成工程后、交给 AutoShop 之前，把 AutoShop 编译会报的错误/警告先查一遍。

    python compile_check.py <工程目录> [--strict]    # 对磁盘上的工程做一次"编译"
    compile_project(project)                         # Project.save() 落盘前调用(含尚未写盘的新内容)

返回 (errors, warnings)；errors 非空时 Project.save 拒绝写盘。
检查内容：
  错误  操作数未定义 / 软元件八进制与位索引校验 / 枚举类型与成员校验 / 结构体(含嵌套结构体)或 FB 成员不存在
        非数组下标访问 / 常量数组下标越界
        CALL 的子程序不存在；CALL_FB / CALL_FC / BLK 存在性、实例匹配、引脚个数、输出引脚不可接常量、类型冲突
        ST：词法扫描(支持嵌套注释、字符串、16#/2#/T#/TYPE#/科学计数法/LD 常量/字元件 :D/:E 后缀、
            结构体嵌套与 FB 成员链、枚举 Enum.Member、内置函数、命名参数、VAR 声明、REGION 分组)、
            块关键字与括号配对、EXIT/CONTINUE 循环上下文、FC 返回值赋值、语句缺 ';'、标识符与成员校验
  警告  双线圈输出(跨 .LD 全局双线圈 + 单个 .FB/.FC 内部双线圈)
        子程序没被任何 LD/ST 调用(AutoShop 可能不编译它)
        同一个 FB 实例被多处 CALL_FB；使用 MC_* 轴控指令但工程未配置 EtherCAT 轴
"""
import os
import re
import sys

import autoshop_ld as L
import blk_lib
import ld_model as M
import ld_vars as V
import st_file

T_ENUM = getattr(V, 'T_ENUM', 0x4000)

_ST_KW = {
    'IF', 'THEN', 'ELSE', 'ELSIF', 'END_IF', 'FOR', 'TO', 'BY', 'DO', 'END_FOR', 'WHILE', 'END_WHILE', 'REPEAT',
    'UNTIL', 'END_REPEAT', 'CASE', 'OF', 'END_CASE', 'EXIT', 'RETURN', 'CONTINUE',
    'REGION', 'END_REGION',
    'AND', 'OR', 'XOR', 'NOT', 'MOD', 'TRUE', 'FALSE', 'ON', 'OFF', 'NULL',
    'VAR', 'VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR_TEMP', 'VAR_GLOBAL', 'END_VAR',
    'CONSTANT', 'RETAIN', 'AT', 'ARRAY', 'STRUCT', 'END_STRUCT', 'ENUM', 'END_ENUM',
    'TYPE', 'END_TYPE', 'UNION', 'END_UNION',
    'FUNCTION', 'END_FUNCTION', 'FUNCTION_BLOCK', 'END_FUNCTION_BLOCK', 'PROGRAM', 'END_PROGRAM',
    'BOOL', 'BYTE', 'WORD', 'DWORD', 'LWORD', 'SINT', 'USINT', 'INT', 'UINT', 'DINT', 'UDINT',
    'LINT', 'ULINT', 'REAL', 'LREAL', 'STRING', 'TIME', 'DATE', 'TOD', 'DT', 'IP', 'POINTER',
}

# H5U&Easy 编程手册 7.1.7 LiteST 指令一览表 + 指令手册第 3 章指令速查表 + IEC 61131-3 标准内置函数(全大写)
_ST_BUILTINS = {
    # 数学 / 数值 / 三角 / 选择 / 矩阵 / 四则运算
    'ABS', 'DABS', 'DEABS', 'SQRT', 'SQR', 'ESQR', 'LN', 'LOG', 'LOGE', 'EXP', 'EXPT', 'POW',
    'SIN', 'COS', 'TAN', 'ASIN', 'ACOS', 'ATAN', 'ATAN2', 'RAD', 'DEG', 'SINH', 'COSH', 'TANH',
    'TRUNC', 'ROUND', 'CEIL', 'CELL', 'FLOOR', 'FRAC',
    'MIN', 'MAX', 'LIMIT', 'SEL', 'MUX',
    'WSUM', 'MEAN', 'ZONE', 'SCL', 'SCL2', 'SCALE_X', 'NORM_X', 'NEG', 'ENEG', 'RAND',
    'ADD', 'SUB', 'MUL', 'DIV', 'EADD', 'ESUB', 'EMUL', 'EDIV', 'INC', 'DEC',
    'CMP', 'ECMP', 'ZCP', 'EZCP', 'RAMP', 'SORTR', 'SORTC', 'SER', 'CCD', 'CRC', 'LRC',
    'MAND', 'MOR', 'MXOR', 'MXNR', 'MINV',
    # 位操作 / 移位 / 传送 / 数据转换 / 内存
    'SHL', 'SHR', 'ROL', 'ROR', 'RCL', 'RCR', 'SFTR', 'SFTL', 'WSFR', 'WSFL', 'SFWR', 'SFRD', 'SFR', 'SFL',
    'BIT_AND', 'BIT_OR', 'BIT_XOR', 'BIT_NOT', 'WAND', 'WOR', 'WXOR', 'SWAP', 'BON', 'SUM',
    'MOV', 'DMOV', 'EMOV', 'FMOV', 'BMOV', 'SMOV', 'EFMOV', 'CML', 'XCH',
    'GRY', 'DGRY', 'GBIN', 'DGBIN', 'BCD', 'BIN', 'FLT', 'EBCD', 'EBIN', 'DABIN', 'BINDA',
    'BITW', 'WBIT', 'WTOB', 'BTOW', 'UNI', 'WTODW', 'DWTOW', 'DIS', 'ASCI', 'HEX', 'DECO', 'ENCO',
    'MCPY', 'MSET', 'MEMCPY', 'MEMSET', 'SIZEOF', 'ADR',
    'STRINGTOARY', 'ARYTOSTRING', 'TOARYBYTE', 'ARYBYTETO',
    # 输出 / 边沿 / 流程 / 中断 / 授权
    'SET', 'RST', 'ZSET', 'ZRST', 'ISET', 'IRST', 'IZSET', 'IZRST', 'OUT', 'IOUT',
    'IRDBIT', 'IWRBIT', 'PLS', 'PLF', 'ALT', 'R_TRIG', 'F_TRIG', 'SR', 'RS',
    'EI', 'DI', 'WDT', 'PROG_AUTH', 'PARAS', 'SYSHC_APPBACKUP',
    # 字符串
    'LEN', 'LEFT', 'RIGHT', 'MID', 'MIDR', 'MIDW', 'CONCAT', 'INSERT', 'DELETE', 'REPLACE',
    'FIND', 'INSTR', 'STRCMP', 'CLEARSTRING', 'STR', 'STRMOV', 'VAL', 'ESTR', 'EVAL',
    # 数组
    'ARYMAX', 'ARYMIN', 'ARYSEARCH', 'SIZEOFARY', 'ARYMOVE', 'ARYEXCHANGE', 'CLEAR',
    'ARYADDV', 'ARYSUBV', 'ARYSHL', 'ARYSHR', 'ARYAND', 'ARYOR', 'ARYXOR', 'ARYXORN',
    'ARYMEAN', 'ARYSD', 'FDEL', 'FINS', 'POP',
    # 定时器 / 计数器 / 时钟
    'TON', 'TOF', 'TP', 'TPR', 'TONR', 'TOFR', 'TACR', 'CTU', 'CTD', 'CTUD',
    'GETSYSTEMTIMEMS', 'GETSYSTEMTIMEUS',
    'TCMP', 'TZCP', 'TADD', 'TSUB', 'HTOS', 'STOH', 'TRD', 'TWR', 'HOUR', 'TZSET', 'TZGET',
    # 指针
    'PTGET', 'PTINC', 'PTDEC', 'PTADD', 'PTSUB', 'PTSET', 'PTMOV',
    # MC 轴控 (EtherCAT / 脉冲 / CANopen / 轮廓 / 轴组 / 凸轮齿轮)
    'MC_POWER', 'MC_RESET', 'MC_READSTATUS', 'MC_READAXISERROR', 'MC_READDIGITALINPUT',
    'MC_READACTUALPOSITION', 'MC_READACTUALVELOCITY', 'MC_READACTUALTORQUE', 'MC_SETPOSITION',
    'MC_TOUCHPROBE', 'MC_MOVERELATIVE', 'MC_MOVEABSOLUTE', 'MC_MOVEVELOCITY', 'MC_JOG',
    'MC_TORQUECONTROL', 'MC_HOME', 'MC_STOP', 'MC_HALT', 'MC_SETOVERRIDE', 'MC_MOVEFEED',
    'MC_MOVEFEEDDELAY', 'MC_MOVEBUFFER', 'MC_IMMEDIATESTOP', 'MC_MOVESUPERIMPOSED',
    'MC_MOVEVELOCITYCSV', 'MC_SYNCMOVEVELOCITY', 'MC_SYNCTORQUECONTROL', 'MC_SETAXISCONFIGPARA',
    'MC_FOLLOWVELOCITY', 'MC_FOLLOWPOSITION', 'MC_RESETFOLLOWINGERROR', 'MC_BACKLASHCOMPENSATE',
    'MC_HANDWHEELCOUPLE', 'MC_MOVEVELOCITYPV', 'MC_MOVEABSRELPP', 'MC_JOGP', 'MC_MOVEBUFFERPP',
    'MC_TORQUECONTROLPT', 'MC_CAMIN', 'MC_CAMINV2', 'MC_CAMOUT', 'MC_CAMTABLESELECT',
    'MC_GETCAMTABLEPHASE', 'MC_GETCAMTABLEDISTANCE', 'MC_DIGITALCAMSWITCH', 'MC_GEARIN',
    'MC_GEARINPOS', 'MC_GEAROUT', 'MC_PHASING', 'MC_SAVECAMTABLE', 'MC_GENERATECAMTABLE',
    'MC_COMBINEAXES', 'MC_MOVELINEAR', 'MC_MOVECIRCULAR', 'MC_MOVEELLIPSE', 'MC_GROUPSTOP', 'MC_GROUPPAUSE',
    'MC_POWER_CO', 'MC_RESET_CO', 'MC_HALT_CO', 'MC_STOP_CO', 'MC_MOVEABSOLUTE_CO',
    'MC_MOVERELATIVE_CO', 'MC_MOVEVELOCITY_CO', 'MC_JOG_CO', 'MC_HOME_CO',
    'MC_WRITEPARAMETER', 'MC_READPARAMETER', 'MC_WRITEPARAMETER_CO', 'MC_READPARAMETER_CO',
    # HC 高速计数 / ENC 编码器轴
    'HC_COUNTER', 'HC_PRESET', 'HC_TOUCHPROBE', 'HC_COMPARE', 'HC_ARRAYCOMPARE', 'HC_STEPCOMPARE',
    'ENC_COUNTER', 'ENC_RESET', 'ENC_PRESET', 'ENC_TOUCHPROBE', 'ENC_COMPARE', 'ENC_ARRAYCOMPARE',
    'ENC_STEPCOMPARE', 'ENC_GROUPARRAYCOMPARE', 'ENC_READSTATUS', 'ENC_DIGITALOUTPUT',
    'ENC_RESETCOMPARE', 'ENC_SETUNIT', 'ENC_SETLINEROTATIONMODE', 'ENC_SETCOMPAREOUTPUTPARA',
    # 通信 / PID / 系统
    'ETC_READPARAMETER_COE', 'ETC_WRITEPARAMETER_COE', 'ETC_RESTARTMASTER', 'GETSERVOSN', 'AXIS_CTRL',
    'SERIALRCV', 'SERIALSR', 'SERIALSEND', 'MB_MASTER', 'MB_CLIENT', 'MB_SLAVE', 'SYSHC_NTPCLIENT',
    'TCP_LISTEN', 'TCP_ACCEPT', 'TCP_CONNECT', 'TCP_CLOSE', 'TCP_SEND', 'TCP_RECEIVE',
    'UDP_BIND', 'UDP_SEND', 'UDP_RECEIVE', 'UDP_JOINGROUP',
    'OPCUA_SERVER_SHUTDOWN', 'CANBUS_DEVRXMSG', 'CANBUS_DEVTXMSG',
    'SFTP_GETFILE', 'SFTP_PUTFILE', 'SFTP_GETFILELIST', 'SFTP_CREATEDIR', 'SFTP_DELETEFILE',
    'SFTP_MOVEFILE', 'SFTP_RENAMEFILE',
    'EIP_GENERIC_SERVICE', 'EIP_GET_ATTRIBUTES_ALL', 'EIP_GET_ATTRIBUTE_SINGLE',
    'EIP_SET_ATTRIBUTES_ALL', 'EIP_SET_ATTRIBUTE_SINGLE', 'EIP_APPLY_ATTRIBUTE',
    'EIP_NOP', 'EIP_RESET', 'EIP_START', 'EIP_STOP', 'EIP_OPENWITHDATASIZE', 'EIP_CLOSE', 'EIP_READ', 'EIP_WRITE',
    'PID', 'PID_AT', 'PID_ATC', 'GL20_WRITECONFIGPARAM',
}

_ST_CONV_TYPES = (
    r'(?:BOOL|BYTE|WORD|DWORD|LWORD|SINT|USINT|INT|UINT|DINT|UDINT|LINT|ULINT|REAL|LREAL|STRING|TIME|IP|ENUM)'
)
_ST_CONV_RE = re.compile(rf'^(?:{_ST_CONV_TYPES}_TO_{_ST_CONV_TYPES}|TO_{_ST_CONV_TYPES})$', re.I)

_ST_PAIRS = [
    ('IF', 'END_IF'), ('FOR', 'END_FOR'), ('WHILE', 'END_WHILE'),
    ('CASE', 'END_CASE'), ('REPEAT', 'END_REPEAT'), ('REGION', 'END_REGION'),
]
_LOOP_OPENS = {'FOR', 'WHILE', 'REPEAT'}
_LOOP_CLOSES = {'END_FOR', 'END_WHILE', 'END_REPEAT'}
_VAR_OPENS = {'VAR', 'VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR_TEMP', 'VAR_GLOBAL'}

# H5U/Easy 软元件：X/Y 八进制，其余十进制
_BIT_DEVS = {'X', 'Y', 'M', 'S', 'B', 'SM', 'HM', 'HS', 'SB', 'L', 'F'}
_WORD16_DEVS = {'D', 'R', 'W', 'SD', 'HD', 'SW', 'T', 'HT', 'C', 'Z', 'V'}
_WORD32_DEVS = {'HC'}
_READONLY_DEVS = {'X', 'SM'}

_ST_RAW_RE = re.compile(
    r'^(?:[XY][0-7]+|[MDSTCRBWLF]\d+|(?:SM|SD|HD|HM|HS|HT|HC|SW|SB)\d+|[ZV]\d+)$',
    re.I,
)
_ST_LD_LIT_RE = re.compile(r'^(?:K-?\d+|H[0-9A-Fa-f]+|E-?\d+(?:\.\d+)?(?:E[+-]?\d+)?)$', re.I)
_BAD_OCTAL_RE = re.compile(r'^([XY])(\d+)(?:\.(\d+))?(?:[ZV]\d+)?$', re.I)
_DEV_PARSE_RE = re.compile(
    r'^(SM|SD|HD|HM|HS|HT|HC|SW|SB|[XYMDSTCRBWLFZV])(\d+)(?:\.(\d+))?(?:[ZV]\d+)?$',
    re.I,
)
_KGROUP_RE = re.compile(
    r'^K([1-8])(SM|HM|HS|[XYMSB])(\d+)$',
    re.I,
)
_ST_TOK_RE = re.compile(
    r"(?P<NL>\n)"
    r"|(?P<WS>[ \t\r]+)"
    r"|(?P<LINE_CMT>//[^\n]*)"
    r"|(?P<STR>'(?:[^'$\n]|$.)*'|\"(?:[^\"$\n]|$.)*\")"
    r"|(?P<TYPED_LIT>(?:BOOL|BYTE|WORD|DWORD|LWORD|SINT|USINT|INT|UINT|DINT|UDINT|LINT|ULINT|REAL|LREAL|STRING|TIME|T|DATE|D|TOD|TIME_OF_DAY|DT|DATE_AND_TIME)#(?:[0-9]+#)?[0-9A-Za-z_.:+-]+)"
    r"|(?P<BASE_LIT>(?:2|8|10|16)#[0-9A-Fa-f_]+)"
    r"|(?P<NUM>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"|(?P<OP>:=|=>|<=|>=|<>|\.\.|\*\*|[()\[\],;:.+\-*/=<>])"
    r"|(?P<ID>[A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)",
    re.I,
)


def _normalize_enum_defs(enum_defs):
    """将 Project.enum_defs() 归一化为 {ENUM_NAME_UP: {MEMBER_NAME_UP, ...}}。"""
    if not enum_defs:
        return {}
    out = {}
    for ename, members in enum_defs.items():
        ek = (ename.decode('gbk', 'replace') if isinstance(ename, bytes) else str(ename)).upper()
        mset = set()
        if isinstance(members, dict):
            for k in members:
                mset.add((k.decode('gbk', 'replace') if isinstance(k, bytes) else str(k)).upper())
        elif isinstance(members, (list, tuple, set)):
            for item in members:
                if isinstance(item, dict):
                    mn = item.get('name', '')
                elif isinstance(item, (list, tuple)) and item:
                    mn = item[0]
                else:
                    mn = item
                if isinstance(mn, bytes):
                    mn = mn.decode('gbk', 'replace')
                if mn:
                    mset.add(str(mn).upper())
        out[ek] = mset
    return out


def _lex_st(code):
    """IEC 61131-3 / LiteST 词法扫描器：处理嵌套 (* *)、// 注释、字符串、进制/类型/时间/科学计数法字面量。
    返回 [(kind, value, line), ...] 与去注释/字符串后的逐行文本(用于分号检查)。"""
    code = code.replace('\r\n', '\n').replace('\r', '\n')
    tokens = []
    clean_chars = []
    tok_append = tokens.append
    cc_append = clean_chars.append
    line = 1
    if '(*' not in code:
        pos = 0
        for m in _ST_TOK_RE.finditer(code):
            ms = m.start()
            if ms > pos:
                cc_append(code[pos:ms])
            pos = m.end()
            kind = m.lastgroup
            if kind == 'NL':
                line += 1
                cc_append('\n')
            elif kind == 'WS' or kind == 'LINE_CMT':
                cc_append(' ')
            elif kind == 'STR':
                tok_append(('STR', m.group(0), line))
                cc_append("''")
            else:
                val = m.group(0)
                tok_append((kind, val, line))
                cc_append(val)
        if pos < len(code):
            cc_append(code[pos:])
        return tokens, ''.join(clean_chars)

    i, n = 0, len(code)
    tok_match = _ST_TOK_RE.match
    while i < n:
        # 块注释 (* ... *)，支持嵌套
        if code[i] == '(' and code.startswith('(*', i):
            depth = 1
            i += 2
            while i < n and depth > 0:
                if code[i] == '(' and code.startswith('(*', i):
                    depth += 1
                    i += 2
                elif code[i] == '*' and code.startswith('*)', i):
                    depth -= 1
                    i += 2
                else:
                    if code[i] == '\n':
                        line += 1
                        cc_append('\n')
                    i += 1
            cc_append(' ')
            continue
        m = tok_match(code, i)
        if not m:
            cc_append(code[i])
            i += 1
            continue
        kind = m.lastgroup
        val = m.group(0)
        i = m.end()
        if kind == 'NL':
            line += 1
            cc_append('\n')
        elif kind == 'WS' or kind == 'LINE_CMT':
            cc_append(' ')
        elif kind == 'STR':
            tok_append(('STR', val, line))
            cc_append("''")
        else:
            tok_append((kind, val, line))
            cc_append(val)
    return tokens, ''.join(clean_chars)


def _parse_st_var_decls(tokens):
    """收集 ST 内部 VAR ... END_VAR 块中声明的局部变量名，返回 (local_names_upper, decl_token_indices)。"""
    locals_set = set()
    decl_idxs = set()
    in_var = False
    i, n = 0, len(tokens)
    while i < n:
        k, v, _ln = tokens[i]
        u = v.upper() if k == 'ID' else ''
        if k == 'ID' and u in _VAR_OPENS:
            in_var = True
            decl_idxs.add(i)
            i += 1
            continue
        if in_var:
            decl_idxs.add(i)
            if k == 'ID' and u == 'END_VAR':
                in_var = False
                i += 1
                continue
            # 变量声明形如 a, b : INT := 0;
            if k == 'ID' and u not in _ST_KW:
                j = i
                saw_colon = False
                while j < n and tokens[j][1] != ';':
                    if tokens[j][1] == ':':
                        saw_colon = True
                        break
                    if tokens[j][1] == ':=':
                        break
                    j += 1
                if saw_colon:
                    locals_set.add(u)
            i += 1
            continue
        i += 1
    return locals_set, decl_idxs


def _raw_dev_bit_limit(raw_tok, wide_32=False):
    """返回软元件支持的最大位宽(16/32)，位软元件返回 0，非软元件返回 None。"""
    m = _DEV_PARSE_RE.match(raw_tok)
    if not m:
        return None
    dev = m.group(1).upper()
    if dev in _BIT_DEVS:
        return 0
    if dev in _WORD32_DEVS or wide_32:
        return 32
    if dev in _WORD16_DEVS:
        return 16
    return None


def _advance_array_info(cur_info, num_indices=1):
    """沿数组下标推进类型信息(支持 1D/2D、结构体数组、枚举数组、STRING 字节下标)。"""
    if not cur_info:
        return None
    if cur_info['kind'] == V.T_ARRAY:
        dims = cur_info.get('dims')
        if dims and len(dims) > num_indices:
            rem = dims[num_indices:]
            return {
                'kind': V.T_ARRAY, 'elem': cur_info.get('elem'), 'count': rem[0], 'dims': rem,
                'struct': None, 'enum': None,
                'elem_struct': cur_info.get('elem_struct'), 'elem_enum': cur_info.get('elem_enum'),
                'fb': None, 'usage': None,
            }
        if cur_info.get('elem_struct'):
            return _make_info(V.T_STRUCT, struct=cur_info['elem_struct'])
        if cur_info.get('elem_enum'):
            return _make_info(T_ENUM, enum=cur_info['elem_enum'])
        return _make_info(cur_info.get('elem'))
    if cur_info['kind'] == V.T_STRING:
        return _make_info(V.T_BYTE)
    return None


_BLK_UPPER = {k.upper(): v for k, v in blk_lib.BLK.items()}
_BLK_VALID_PINS = {
    k: {p.upper() for p in ([en] if en else []) + list(ins_p) + list(outs_p)}
    for k, (en, _w, ins_p, outs_p) in _BLK_UPPER.items()
}
_RE_VAR_START = re.compile(r'^VAR(?:_INPUT|_OUTPUT|_IN_OUT|_TEMP|_GLOBAL)?\b')
_RE_END_VAR = re.compile(r'^END_VAR\b')
_RE_REGION = re.compile(r'^(?:REGION|END_REGION)\b')
_RE_TAIL_WORD = re.compile(r'[A-Za-z_]+$')
_RE_BLOCK_END = re.compile(r'^(?:END_\w+|ELSE|REPEAT)\s*;?$')
_RE_LINE_CONT = re.compile(r'(?:\bAND|\bOR|\bXOR|\bNOT|[+\-*/=<>(,\[]|:=|=>)$')
_RE_NEXT_CONT = re.compile(r'^(?:(?:AND|OR|XOR)\b|<>|<=|>=|[+\-*/=<>)\]])')
_RE_CTRL_HEAD = re.compile(r'^(?:CASE|IF|ELSIF|WHILE|FOR|UNTIL)\b')
_RE_DEC_INT = re.compile(r'^\d+$')
_RE_HEX_LIT = re.compile(r'^(?:16#|2#|8#)', re.I)
_RE_CMT_CALL = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)\s*\(')
_RE_SBR_PREFIX = re.compile(r'^SBR_(?:\d+_)?', re.I)
_RE_POU_PREFIX = re.compile(r'^(?:FB|FC)_', re.I)
_TAIL_KW_SET = frozenset({'THEN', 'ELSE', 'DO', 'OF', 'REPEAT'})


def check_st(fn, code, env, subs, fbs, fcs, struct_members, fb_members, raw_ok=None, called_out=None, enum_defs=None):
    """检查单个 ST 文件的语法、配对、循环上下文、分号、软元件位索引、枚举与符号成员链。"""
    errs = []
    tokens, clean_text = _lex_st(code)
    local_vars, decl_idxs = _parse_st_var_decls(tokens)
    enums = _normalize_enum_defs(enum_defs)
    enum_members_all = set()
    for _ms in enums.values():
        enum_members_all |= _ms
    blk_upper = _BLK_UPPER
    fc_self = os.path.splitext(os.path.basename(fn))[0].upper() if fn.upper().endswith('.FC') else None

    # 1. 关键字配对与括号配对
    id_counts = {}
    op_counts = {'(': 0, ')': 0, '[': 0, ']': 0}
    for k, v, _ in tokens:
        if k == 'ID':
            u = v.upper()
            id_counts[u] = id_counts.get(u, 0) + 1
        elif k == 'OP' and v in op_counts:
            op_counts[v] += 1
    for a, b in _ST_PAIRS:
        na, nb = id_counts.get(a, 0), id_counts.get(b, 0)
        if na != nb:
            errs.append(f'{fn}: {a} 与 {b} 不配对({na} 个 {a}, {nb} 个 {b})')
    v_open = sum(id_counts.get(u, 0) for u in _VAR_OPENS)
    v_close = id_counts.get('END_VAR', 0)
    if v_open != v_close:
        errs.append(f'{fn}: VAR 与 END_VAR 不配对({v_open} 个 VAR, {v_close} 个 END_VAR)')
    for op_a, op_b in (('(', ')'), ('[', ']')):
        na, nb = op_counts[op_a], op_counts[op_b]
        if na != nb:
            errs.append(f'{fn}: 括号 {op_a}{op_b} 不配对({na} vs {nb})')

    # 2. 语句分号检查(支持跨行括号表达式、多行布尔/算术续行、多行函数调用、REGION、UNTIL)
    paren_depth = 0
    in_var_block = False
    clean_lines = clean_text.split('\n')
    n_lines = len(clean_lines)
    for idx, raw_line in enumerate(clean_lines):
        lineno = idx + 1
        s = raw_line.strip()
        if not s:
            continue
        up_s = s.upper()
        if _RE_VAR_START.match(up_s):
            in_var_block = True
            continue
        if _RE_END_VAR.match(up_s):
            in_var_block = False
            continue
        if _RE_REGION.match(up_s):
            continue
        # 追踪跨行 () / [] 深度
        net_delta = s.count('(') + s.count('[') - s.count(')') - s.count(']')
        prev_depth = paren_depth
        paren_depth = max(0, paren_depth + net_delta)
        if paren_depth > 0:
            continue                                       # 未闭合的多行括号调用/表达式
        if s.endswith(';'):
            continue
        m_tw = _RE_TAIL_WORD.search(up_s)
        if m_tw and m_tw.group(0) in _TAIL_KW_SET:
            continue
        if _RE_BLOCK_END.match(up_s):
            continue
        if _RE_LINE_CONT.search(up_s):
            continue
        if _RE_CTRL_HEAD.match(up_s) or s.endswith(':'):
            continue
        if in_var_block and s.endswith(':'):
            continue
        if prev_depth > 0 and s.endswith(');'):
            continue
        # 前瞻下一非空行：若以 AND/OR/XOR 或二元运算符开头，视为合法多行续行
        j = idx + 1
        while j < n_lines and not clean_lines[j].strip():
            j += 1
        if j < n_lines and _RE_NEXT_CONT.match(clean_lines[j].strip().upper()):
            continue
        errs.append(f'{fn} 第{lineno}行: 语句缺少 ";"  ({s})')

    # 2.5 AutoShop STCompiler.dll 特有位运算规范预检(提前在离线编译期拦截)
    nt = len(tokens)
    for ti in range(nt - 1):
        tk, tv, tln = tokens[ti]
        if tk == 'ID' and tv.upper() in ('AND', 'OR', 'XOR'):
            nk, nv, _ = tokens[ti + 1]
            if nk == 'NUM' and _RE_DEC_INT.match(nv):
                errs.append(f'{fn} 第{tln}行: AutoShop ST 位运算 {tv} 右侧常量应使用进制字面量(如 16#0001)，不能写十进制整数 {nv}')
            elif nk == 'BASE_LIT' and _RE_HEX_LIT.match(nv):
                # 检查 (x AND 16#0001) <> 0 这类直接比较位运算结果的写法
                if ti + 3 < nt and tokens[ti + 2][0] == 'OP' and tokens[ti + 2][1] == ')' and tokens[ti + 3][0] == 'OP' and tokens[ti + 3][1] in ('=', '<>', '<', '>', '<=', '>='):
                    errs.append(f'{fn} 第{tln}行: AutoShop ST 不支持对位运算表达式直接比较，请先赋值给临时变量再比较')

    # 2.6 AutoShop STCompiler.dll FindPretreat 防栈溢出预检
    # 实测 AutoShop 原生 ST 预处理会扫 // 注释中的 "<FB/FC名> (" 及重尾子程序名，易引发 0xC0000005 栈溢出
    pou_call_names = fbs | fcs
    if pou_call_names:
        for c_ln, raw_l in enumerate(code.replace('\r\n', '\n').replace('\r', '\n').split('\n'), 1):
            cpos = raw_l.find('//')
            if cpos < 0:
                continue
            cmt = raw_l[cpos + 2:]
            for cm in _RE_CMT_CALL.finditer(cmt):
                cn = cm.group(1)
                if cn.upper() in pou_call_names:
                    errs.append(
                        f'{fn} 第{c_ln}行: ST 注释中出现 "{cn}(" 可能触发 AutoShop 原生 STCompiler 依赖扫描异常(栈溢出)，'
                        f'请去掉注释中紧跟在 {cn} 后的括号'
                    )
        if fn.upper().endswith('.ST'):
            stem = os.path.splitext(os.path.basename(fn))[0]
            sbr_tail = _RE_SBR_PREFIX.sub('', stem).upper()
            if sbr_tail and sbr_tail != stem.upper():
                for pou_u in pou_call_names:
                    pou_tail = _RE_POU_PREFIX.sub('', pou_u)
                    if pou_tail and pou_tail == sbr_tail:
                        errs.append(
                            f'{fn}: 子程序名 {stem} 去掉前缀后与 {pou_u} 重名({sbr_tail})，'
                            f'AutoShop 原生 STCompiler 预处理可能发生循环依赖栈溢出，请改用不重尾的子程序名'
                        )
                        break

    # 3. 标识符、成员链、枚举、循环上下文、调用参数与子程序可达性检查
    all_callables = _ST_BUILTINS | set(blk_upper) | fbs | fcs | set(subs)
    raw_check = raw_ok or (lambda w: bool(_ST_RAW_RE.match(w)))
    call_stack = []                         # 记录当前所在函数/FB 调用栈: [callee_upper_or_None]
    loop_depth = 0
    reported = set()

    def _err(key, msg):
        if key not in reported:
            reported.add(key)
            errs.append(msg)

    i, n = 0, len(tokens)
    while i < n:
        k, v, ln = tokens[i]
        if k == 'OP' and v == '(':
            callee = tokens[i - 1][1].upper() if (i > 0 and tokens[i - 1][0] == 'ID') else None
            call_stack.append(callee)
            i += 1
            continue
        if k == 'OP' and v == ')':
            if call_stack:
                call_stack.pop()
            i += 1
            continue
        if i in decl_idxs or k != 'ID':
            i += 1
            continue

        u = v.upper()
        # REGION <任意分组名>：跳过本行剩余 token
        if u == 'REGION':
            i += 1
            while i < n and tokens[i][2] == ln:
                i += 1
            continue
        # 循环深度与 EXIT/CONTINUE 校验
        if u in _LOOP_OPENS:
            loop_depth += 1
            i += 1
            continue
        if u in _LOOP_CLOSES:
            loop_depth = max(0, loop_depth - 1)
            i += 1
            continue
        if u in ('EXIT', 'CONTINUE'):
            if loop_depth == 0:
                _err(('loop_ctrl', ln, u), f'{fn} 第{ln}行: {v} 只能在 FOR/WHILE/REPEAT 循环内使用')
            i += 1
            continue
        # 跳过前导 '.' 的成员名(由根标识符分支统一校验)
        if i > 0 and tokens[i - 1][0] == 'OP' and tokens[i - 1][1] == '.':
            i += 1
            continue
        # 关键字与内置转换函数
        if u in _ST_KW or _ST_CONV_RE.match(u):
            i += 1
            continue
        # 在函数/FB/BLK 调用括号内的具名参数 (Param := ... 或 OutParam => ...)
        if call_stack and i + 1 < n and tokens[i + 1][0] == 'OP' and tokens[i + 1][1] in (':=', '=>'):
            callee = call_stack[-1]
            if callee in fb_members and u not in fb_members[callee]:
                _err(('param', callee, u), f'{fn} 第{ln}行: {callee} 没有引脚/成员 {v}')
            elif callee in env and env[callee]['kind'] == 'INST':
                fbn = env[callee]['fb']
                if fbn in fb_members and u not in fb_members[fbn]:
                    _err(('param', fbn, u), f'{fn} 第{ln}行: 实例 {callee}({fbn}) 没有引脚/成员 {v}')
            elif callee in blk_upper:
                valid_pins = _BLK_VALID_PINS[callee]
                if u not in valid_pins:
                    _err(('param', callee, u), f'{fn} 第{ln}行: {callee} 没有引脚 {v}')
            i += 1
            continue
        # 子程序调用记录
        if u in subs and i + 1 < n and tokens[i + 1][0] == 'OP' and tokens[i + 1][1] == '(':
            if called_out is not None:
                called_out.add(u)
            i += 1
            continue
        # FC 返回值赋值校验：仅允许在 FC 自身内部对 FC 名赋值
        if u in fcs and i + 1 < n and tokens[i + 1][0] == 'OP' and tokens[i + 1][1] == ':=':
            if fc_self != u:
                _err(('fc_assign', ln, u), f'{fn} 第{ln}行: 不能在 {fn} 中给函数 {v} 赋值')
            i += 1
            continue
        # 枚举类型访问: EnumName.Member
        if u in enums and u not in env and u not in local_vars:
            if i + 2 < n and tokens[i + 1][0] == 'OP' and tokens[i + 1][1] == '.' and tokens[i + 2][0] == 'ID':
                mname = tokens[i + 2][1]
                mln = tokens[i + 2][2]
                if mname.upper() not in enums[u]:
                    _err(('enum_mem', u, mname.upper()), f'{fn} 第{mln}行: 枚举 {v} 没有成员 {mname}')
                elif i + 3 < n and tokens[i + 3][0] == 'OP' and tokens[i + 3][1] == ':=':
                    _err(('enum_lhs', ln, u, mname.upper()), f'{fn} 第{ln}行: 枚举成员 {v}.{mname} 为只读常量，不能赋值')
                i += 3
                continue
            _err(('enum_bare', ln, u), f'{fn} 第{ln}行: 枚举类型 {v} 不能直接使用，请使用 {v}.<成员名>')
            i += 1
            continue

        # 裸枚举成员常量 (AutoShop ST 实测语法: IDLE / AUTO 等直接作为只读枚举常量)
        if u in enum_members_all and u not in env and u not in local_vars and u not in all_callables:
            if i + 1 < n and tokens[i + 1][0] == 'OP' and tokens[i + 1][1] == ':=':
                _err(('enum_lhs', ln, u), f'{fn} 第{ln}行: 枚举成员 {v} 为只读常量，不能赋值')
            i += 1
            continue

        # 软元件八进制非法检查(如 X8 / Y9)
        is_raw = raw_check(v)
        if not is_raw and u not in local_vars and u not in env and u not in all_callables:
            mo = _BAD_OCTAL_RE.match(v)
            if mo and any(ch in '89' for ch in mo.group(2)):
                _err(('octal', u), f'{fn} 第{ln}行: 软元件 {v} 为八进制地址，不能包含数字 8/9')
                i += 1
                continue
            # LiteST 支持 LD 风格常量 K100 / HFF / E1.5
            if _ST_LD_LIT_RE.match(v):
                if u.startswith('E') and i + 2 < n and tokens[i + 1] == ('OP', '.', ln) and tokens[i + 2][0] == 'NUM':
                    i += 3
                else:
                    i += 1
                continue
            _err(('undef', u), f'{fn} 第{ln}行: 标识符未定义 {v}')
            i += 1
            continue

        # 字软元件在 LiteST 中的 :D / :E 后缀(如 D0:D, D0:E)
        wide_32 = False
        j = i + 1
        if is_raw and j + 1 < n and tokens[j] == ('OP', ':', ln) and tokens[j + 1][0] == 'ID' and tokens[j + 1][2] == ln:
            suf = tokens[j + 1][1].upper()
            if suf in ('D', 'E'):
                wide_32 = (suf == 'D')
                j += 2
                i = j - 1

        # 若后跟下标 '[' 或成员访问 '.'，顺着成员链校验结构体(含嵌套结构体)/FB 成员与位索引
        cur_info = env.get(u)
        while j < n:
            if tokens[j][0] == 'OP' and tokens[j][1] == '[':
                depth = 1
                jj = j + 1
                commas = 0
                while jj < n and depth > 0:
                    if tokens[jj][0] == 'OP' and tokens[jj][1] == '[':
                        depth += 1
                    elif tokens[jj][0] == 'OP' and tokens[jj][1] == ']':
                        depth -= 1
                    elif depth == 1 and tokens[jj][0] == 'OP' and tokens[jj][1] == ',':
                        commas += 1
                    jj += 1
                cur_info = _advance_array_info(cur_info, commas + 1)
                j = jj
                continue
            if tokens[j][0] == 'OP' and tokens[j][1] == '.' and j + 1 < n:
                nxt_k, nxt_v, nxt_ln = tokens[j + 1]
                if nxt_k == 'NUM' and nxt_v.isdigit():
                    bit = int(nxt_v)
                    if is_raw and cur_info is None:
                        lim = _raw_dev_bit_limit(v, wide_32=wide_32)
                        if lim == 0:
                            _err(('bit_dev', ln, v, nxt_v), f'{fn} 第{nxt_ln}行: 位软元件 {v} 不支持按位访问 .{nxt_v}')
                        elif lim is not None and not (0 <= bit < lim):
                            _err(('bit_rng', ln, v, nxt_v), f'{fn} 第{nxt_ln}行: 软元件 {v} 位索引 .{nxt_v} 超出范围(0..{lim - 1})')
                    elif cur_info is not None:
                        if cur_info['kind'] not in (V.T_INT, V.T_DINT, V.T_BYTE):
                            _err(('bit_type', ln, v, nxt_v), f'{fn} 第{nxt_ln}行: {v} 类型不支持按位访问 .{nxt_v}')
                        else:
                            max_bits = V.BITS.get(cur_info['kind'], 32)
                            if not (0 <= bit < max_bits):
                                _err(('bit_rng', ln, v, nxt_v), f'{fn} 第{nxt_ln}行: {v} 位索引 .{nxt_v} 超出范围(0..{max_bits - 1})')
                    cur_info = _make_info(V.T_BOOL)
                elif nxt_k == 'ID' and cur_info is not None:
                    nu = nxt_v.upper()
                    if cur_info['kind'] == V.T_STRUCT and cur_info['struct'] in struct_members:
                        sm = struct_members[cur_info['struct']]
                        if nu not in sm:
                            _err(('mem', cur_info['struct'], nu),
                                 f'{fn} 第{nxt_ln}行: 结构体 {cur_info["struct"]} 没有成员 {nxt_v}')
                            cur_info = None
                        else:
                            cur_info = sm[nu]
                    elif cur_info['kind'] == 'INST' and cur_info['fb'] in fb_members:
                        fm = fb_members[cur_info['fb']]
                        if nu not in fm:
                            _err(('mem', cur_info['fb'], nu),
                                 f'{fn} 第{nxt_ln}行: 功能块 {cur_info["fb"]} 没有成员 {nxt_v}')
                            cur_info = None
                        else:
                            cur_info = fm[nu]
                    elif cur_info['kind'] not in (V.T_STRUCT, 'INST'):
                        _err(('not_comp', u, nu), f'{fn} 第{nxt_ln}行: {v} 不是结构体或功能块实例，不能访问 .{nxt_v}')
                        cur_info = None
                j += 2
                continue
            break
        i += 1

    return errs


# ------------------------------------------------------------------ 符号环境与操作数类型检查
def _make_info(kind, elem=None, count=None, dims=None, struct=None, enum=None,
               elem_struct=None, elem_enum=None, fb=None, usage=None):
    return {
        'kind': kind, 'elem': elem, 'count': count, 'dims': dims,
        'struct': struct, 'enum': enum,
        'elem_struct': elem_struct, 'elem_enum': elem_enum,
        'fb': fb, 'usage': usage,
    }


def _parse_type_str_info(kind, type_str='', usage=None, struct_names=None, enum_names=None):
    """由 (类型码, 类型串) 构造完整的类型信息字典，支持嵌套结构体、枚举、1D/2D 与结构体/枚举数组。"""
    tstr = type_str.decode('gbk', 'replace') if isinstance(type_str, bytes) else str(type_str or '')
    ts = tstr.strip()
    elem, count, dims, sname, ename, elem_struct, elem_enum = None, None, None, None, None, None, None
    if kind == V.T_ARRAY and '[' in ts and ts.endswith(']'):
        m = re.match(r'^([^\[]+)((?:\[[^\]]+\])+)$', ts)
        if m:
            base = m.group(1).strip().upper()
            raw_dims = re.findall(r'\[([^\]]+)\]', m.group(2))
            parsed_dims = []
            for rd in raw_dims:
                for part in rd.split(','):
                    p_s = part.strip()
                    if p_s.isdigit():
                        parsed_dims.append(int(p_s))
            if parsed_dims:
                dims = tuple(parsed_dims)
                count = parsed_dims[0]
            if base in V.TYPE_NAMES:
                elem = V.TYPE_NAMES[base]
            elif base.startswith('STRING'):
                elem = V.T_STRING
            elif struct_names and base in struct_names:
                elem = V.T_STRUCT
                elem_struct = base
            elif enum_names and base in enum_names:
                elem = T_ENUM
                elem_enum = base
    elif kind == V.T_STRUCT and ts:
        sname = ts.upper()
    elif kind == T_ENUM and ts:
        ename = ts.upper()
    elif kind == 0x100 and ts:
        return _make_info('INST', fb=ts.upper(), usage=usage)
    return _make_info(
        kind, elem=elem, count=count, dims=dims, struct=sname, enum=ename,
        elem_struct=elem_struct, elem_enum=elem_enum, usage=usage,
    )


def _row_to_info(r, struct_names=None, enum_names=None):
    return _parse_type_str_info(
        r['kind'], r.get('type', b''), usage=r.get('usage'),
        struct_names=struct_names, enum_names=enum_names,
    )


def _gvt_to_info(v):
    k = v['a']
    elem, count, dims, sname, ename, elem_struct, elem_enum = None, None, None, None, None, None, None
    if k == V.T_ARRAY and 'arr' in v:
        arr = v['arr']
        elem = arr[2]
        count = arr[3]
        a2 = v.get('arr_2d')
        if a2 and a2[0]:
            dims = (a2[1], a2[2])
        elif len(arr) >= 5 and arr[4]:
            dims = (arr[3], arr[4])
        else:
            dims = (arr[3],)
        if 'stype' in v and v['stype']:
            st_up = (v['stype'].decode('gbk', 'replace') if isinstance(v['stype'], bytes) else str(v['stype'])).upper()
            if elem == V.T_STRUCT:
                elem_struct = st_up
            elif elem == T_ENUM:
                elem_enum = st_up
    elif k == V.T_STRUCT and 'stype' in v:
        sname = (v['stype'].decode('gbk', 'replace') if isinstance(v['stype'], bytes) else str(v['stype'])).upper()
    elif k == T_ENUM:
        st = v.get('stype') or v.get('etype') or b''
        if st:
            ename = (st.decode('gbk', 'replace') if isinstance(st, bytes) else str(st)).upper()
    return _make_info(
        k, elem=elem, count=count, dims=dims, struct=sname, enum=ename,
        elem_struct=elem_struct, elem_enum=elem_enum,
    )


def _build_env(p):
    """构建全工程符号环境：变量/实例/ECAT/结构体成员(含嵌套)/枚举定义/FB&FC成员。"""
    enum_defs = _normalize_enum_defs(p.enum_defs() if hasattr(p, 'enum_defs') else {})
    enum_names = set(enum_defs)
    raw_structs = p.struct_defs()
    struct_names = set(raw_structs)

    env = {}
    for v in p.vt.vars:
        env[v['name'].decode('gbk', 'replace').upper()] = _gvt_to_info(v)
    for name, v in p.ecat_vars().items():
        env.setdefault(name, _gvt_to_info(v))
    for ax in p.ecat_axes():
        env.setdefault(ax, _make_info('AXIS'))
    for x in p.fbi.records:
        env[x.name.decode('gbk', 'replace').upper()] = _make_info(
            'INST', fb=x.fb.decode('gbk', 'replace').upper(),
        )
    struct_members = {}
    for sname, rows in raw_structs.items():
        struct_members[sname] = {
            mn.upper(): _parse_type_str_info(c, ts, struct_names=struct_names, enum_names=enum_names)
            for mn, ts, c, _cm in rows
        }
    fb_members = {}
    for e in p.man.entries():
        if e['FileType'] in ('45', '46', '81', '82'):
            cap = e['Caption'].upper()
            rows = p.fb_rows(e['Caption']) or []
            fb_members[cap] = {
                r['name'].decode('gbk', 'replace').upper(): _row_to_info(r, struct_names, enum_names)
                for r in rows
            }
    return env, struct_members, fb_members, enum_defs


_RAW_LITERAL_RE = re.compile(
    r"^(?:K-?\d+|H[0-9A-Fa-f]+|E-?\d+(?:\.\d+)?(?:E[+-]?\d+)?|-?\d+(?:\.\d+)?(?:E[+-]?\d+)?|TRUE|FALSE|ON|OFF|'[^']*'|\"[^\"]*\")$",
    re.I,
)


def _raw_info(tok):
    """返回原始地址/常量的 (inferred_kind, writable)。"""
    u = tok.upper()
    if tok == '-':
        return None, True
    if _RAW_LITERAL_RE.match(tok):
        if u in ('TRUE', 'FALSE', 'ON', 'OFF'):
            return V.T_BOOL, False
        if tok[0] in ("'", '"'):
            return V.T_STRING, False
        if u.startswith('E') or '.' in tok:
            return V.T_REAL, False
        return 'NUM', False
    mk = _KGROUP_RE.match(u)
    if mk:
        dev = mk.group(2)
        return 'DEV', dev not in _READONLY_DEVS
    md = _DEV_PARSE_RE.match(u)
    if md:
        dev, _num, bit_s = md.group(1), md.group(2), md.group(3)
        writable = dev not in _READONLY_DEVS
        if bit_s is not None or dev in _BIT_DEVS:
            return V.T_BOOL, writable
        return 'DEV', writable
    if '.' in u:
        return V.T_BOOL, True
    return 'DEV', True


def _validate_raw_device(tok):
    """校验直接软元件/常量(含八进制 X/Y 与位索引 .0~.15/.31)，返回 (err_or_None, kind, writable)。"""
    if tok == '-':
        return None, None, True
    if _RAW_LITERAL_RE.match(tok):
        k, wr = _raw_info(tok)
        return None, k, wr
    u = tok.upper()
    mk = _KGROUP_RE.match(u)
    if mk:
        dev, num = mk.group(2), mk.group(3)
        if dev in ('X', 'Y') and any(ch in '89' for ch in num):
            return f'软元件 {tok} 为八进制地址，不能包含数字 8/9', None, False
        return None, 'DEV', dev not in _READONLY_DEVS
    md = _DEV_PARSE_RE.match(u)
    if md:
        dev, num, bit_s = md.group(1), md.group(2), md.group(3)
        if dev in ('X', 'Y') and any(ch in '89' for ch in num):
            return f'软元件 {tok} 为八进制地址，不能包含数字 8/9', None, False
        writable = dev not in _READONLY_DEVS
        if bit_s is not None:
            bit = int(bit_s)
            if dev in _BIT_DEVS:
                return f'位软元件 {tok} 不支持按位访问', None, False
            max_bits = 32 if dev in _WORD32_DEVS else 16
            if not (0 <= bit < max_bits):
                return f'字软元件 {tok} 位索引 .{bit_s} 超出范围(0..{max_bits - 1})', None, False
            return None, V.T_BOOL, writable
        if dev in _BIT_DEVS:
            return None, V.T_BOOL, writable
        return None, 'DEV', writable
    k, wr = _raw_info(tok)
    return None, k, wr


def _validate_ld_operand_info(tok, env, extra_info, subs, struct_members, fb_members, raw_re, enum_defs=None):
    """校验单个梯形图操作数，返回 (err_or_None, info_dict_or_None, writable)。"""
    if tok == '-':
        return None, None, True
    if raw_re.match(tok):
        err, k, wr = _validate_raw_device(tok)
        return err, (_make_info(k) if not err and k is not None else None), wr
    u = tok.upper()
    if u in extra_info:
        return None, extra_info[u], True
    if u in env:
        return None, env[u], True
    if u in subs:
        return None, _make_info('SUB'), False
    enums = enum_defs or {}
    if u in enums:
        return f'枚举类型 {tok} 不能直接使用，请使用 {tok}.<成员名>', None, False
    # 明确拦截非法八进制软元件 X8 / Y9 / X0.1
    mo = _BAD_OCTAL_RE.match(tok)
    if mo:
        if any(ch in '89' for ch in mo.group(2)):
            return f'软元件 {tok} 为八进制地址，不能包含数字 8/9', None, False
        if mo.group(3) is not None:
            return f'位软元件 {tok} 不支持按位访问', None, False
    # 拆解复合表达式: root(.field | [idx])+
    m = re.match(r'^([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)(.*)$', tok)
    if not m or not m.group(2):
        return '既不是直接地址也不在变量表/实例表里', None, False
    root, rest = m.group(1), m.group(2)
    ru = root.upper()
    # 枚举成员 EnumName.Member
    if ru in enums and ru not in extra_info and ru not in env:
        mm = re.fullmatch(r'\.([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)', rest)
        if not mm:
            return f'枚举 {root} 成员访问语法错误: {tok}', None, False
        fld = mm.group(1)
        if fld.upper() not in enums[ru]:
            return f'枚举 {ru} 没有成员 {fld}', None, False
        return None, _make_info(T_ENUM, enum=ru), False

    cur = extra_info.get(ru) or env.get(ru)
    if cur is None:
        return '既不是直接地址也不在变量表/实例表里', None, False
    pos = 0
    cur_label = root
    while pos < len(rest):
        ch = rest[pos]
        if ch == '[':
            end = rest.find(']', pos)
            if end < 0:
                return f'数组下标缺少 ]: {tok}', None, False
            idx_expr = rest[pos + 1:end].strip()
            if cur['kind'] not in (V.T_ARRAY, V.T_STRING):
                return f'{cur_label} 不是数组，不能使用下标 [{idx_expr}]', None, False
            idx_parts = [p.strip() for p in idx_expr.split(',')] if ',' in idx_expr else [idx_expr]
            dims = cur.get('dims') or ((cur['count'],) if cur.get('count') is not None else None)
            for dim_i, idx_s in enumerate(idx_parts):
                if re.fullmatch(r'-?\d+', idx_s) or re.fullmatch(r'K-?\d+', idx_s, re.I):
                    iv = int(idx_s[1:] if idx_s[0] in 'kK' else idx_s)
                    limit = dims[dim_i] if (dims and dim_i < len(dims)) else (cur['count'] if dim_i == 0 else None)
                    if limit is not None and not (0 <= iv < limit):
                        return f'数组 {cur_label} 下标 {iv} 越界(有效范围 0..{limit - 1})', None, False
                else:
                    idx_err, _ii, _iw = _validate_ld_operand_info(
                        idx_s, env, extra_info, subs, struct_members, fb_members, raw_re, enum_defs=enums,
                    )
                    if idx_err:
                        return f'数组下标 {idx_s} 无效: {idx_err}', None, False
            cur = _advance_array_info(cur, len(idx_parts)) or _make_info('UNKNOWN')
            cur_label = f'{cur_label}[{idx_expr}]'
            pos = end + 1
        elif ch == '.':
            mm = re.match(r'\.(\d+|[A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)', rest[pos:])
            if not mm:
                return f'成员语法错误: {tok}', None, False
            fld = mm.group(1)
            fu = fld.upper()
            if fld.isdigit():
                bit = int(fld)
                max_bits = V.BITS.get(cur['kind'], 32)
                if cur['kind'] not in (V.T_INT, V.T_DINT, V.T_BYTE):
                    return f'{cur_label} 类型不支持按位访问 .{fld}', None, False
                if not (0 <= bit < max_bits):
                    return f'位索引 .{fld} 超出范围(0..{max_bits - 1})', None, False
                cur = _make_info(V.T_BOOL)
            elif cur['kind'] == V.T_STRUCT:
                sname = cur['struct']
                if sname in struct_members:
                    if fu not in struct_members[sname]:
                        return f'结构体 {sname} 没有成员 {fld}', None, False
                    cur = struct_members[sname][fu]
                else:
                    cur = _make_info('UNKNOWN')
            elif cur['kind'] == 'INST':
                fbn = cur['fb']
                if fbn in fb_members:
                    if fu not in fb_members[fbn]:
                        return f'功能块 {fbn} 没有成员 {fld}', None, False
                    cur = fb_members[fbn][fu]
                else:
                    cur = _make_info('UNKNOWN')
            else:
                return f'{cur_label} 不是结构体或功能块实例，不能访问成员 .{fld}', None, False
            cur_label = f'{cur_label}.{fld}'
            pos += mm.end()
        else:
            return f'操作数语法错误: {tok}', None, False
    return None, cur, True


def _validate_ld_operand(tok, env, extra_info, subs, struct_members, fb_members, raw_re, enum_defs=None):
    """校验单个梯形图操作数，返回 (err_or_None, inferred_kind, writable)。"""
    err, info, wr = _validate_ld_operand_info(
        tok, env, extra_info, subs, struct_members, fb_members, raw_re, enum_defs=enum_defs,
    )
    return err, (info['kind'] if info else None), wr


def _kinds_compatible(pin_kind, arg_kind, pin_info=None, arg_info=None):
    """检查基础与复合类型是否存在明确冲突(对 PLC 通用软元件 D/R/W 及整数字面量保持宽松)。"""
    if arg_kind in (None, 'DEV', 'UNKNOWN', 'AXIS') or pin_kind in (None, 'DEV', 'UNKNOWN', 'AXIS'):
        return True
    if pin_kind == arg_kind:
        if pin_kind == V.T_STRUCT and pin_info and arg_info:
            ps, as_ = pin_info.get('struct'), arg_info.get('struct')
            if ps and as_ and ps != as_:
                return False
        if pin_kind == T_ENUM and pin_info and arg_info:
            pe, ae = pin_info.get('enum'), arg_info.get('enum')
            if pe and ae and pe != ae:
                return False
        if pin_kind == V.T_ARRAY and pin_info and arg_info:
            pe, ae = pin_info.get('elem'), arg_info.get('elem')
            if pe and ae and pe != ae:
                return False
        return True
    if arg_kind == 'NUM' and pin_kind in (V.T_INT, V.T_DINT, V.T_BYTE, V.T_REAL):
        return True
    # 强类型隔离：STRING / STRUCT / ARRAY / ENUM / IP / POINTER 不能与异类混用
    strict_types = (V.T_STRING, V.T_STRUCT, V.T_ARRAY, T_ENUM, V.T_IP, V.T_POINTER)
    if pin_kind in strict_types or arg_kind in strict_types:
        return False
    # BOOL 与 REAL 明确不兼容
    if (pin_kind == V.T_BOOL and arg_kind == V.T_REAL) or (arg_kind == V.T_BOOL and pin_kind == V.T_REAL):
        return False
    return True


def compile_project(p):
    """对 Project 对象做内部编译(含 _pending 里尚未落盘的新内容)。返回 (errors, warnings)。"""
    import project as PJ
    errs, warns = [], []
    ents = p.man.entries()

    # --- 读入所有 LD/FB/FC/ST(新内容优先；ST 语言 FB/FC 也进入 sts 检查)
    lads, sts = {}, {}
    for e in ents:
        fn = e['FileName']
        up = fn.upper()
        if up.endswith(('.LD', '.FB', '.FC')):
            if fn in p._lads:
                lads[fn] = p._lads[fn][0]
            else:
                if not p._exists(fn):
                    errs.append(f'清单里有 {fn} 但文件不存在')
                    continue
                parsed = L.parse(p._read(fn), up.rsplit('.', 1)[1])
                if parsed.get('body_kind') == 'ST':
                    sts[fn] = parsed['st']['code'].decode('gbk', 'replace')
                else:
                    lads[fn] = parsed['ladder']
        elif up.endswith('.ST'):
            if not p._exists(fn):
                errs.append(f'清单里有 {fn} 但文件不存在')
                continue
            sts[fn] = st_file.parse_st(p._read(fn))['code'].decode('gbk', 'replace')

    # --- 清单登记的其它文件必须在盘上，否则 AutoShop 打开工程弹"打开文件出错"
    for e in ents:
        fn = e['FileName']
        if fn.upper().endswith(('.LD', '.FB', '.FC', '.ST')) or fn in ('NetConfig.cfg', 'EspeciCfg.cfg', 'EIP.data', 'EIP.dat'):
            continue
        if not p._exists(fn):
            errs.append(f'清单里有 {fn} 但文件不存在(AutoShop 打开工程会报错)')

    subs = {e['Caption'].upper(): e['FileName'] for e in ents if e['ProgType'] == '1'}
    fbs = {e['Caption'].upper() for e in ents if e['FileType'] in ('45', '81')}
    fcs = {e['Caption'].upper() for e in ents if e['FileType'] in ('46', '82')}
    inst_fb = {x.name.decode('gbk', 'replace').upper(): x.fb.decode('gbk', 'replace').upper() for x in p.fbi.records}
    env, struct_members, fb_members, enum_defs = _build_env(p)
    struct_names = set(struct_members)
    enum_names = set(enum_defs)
    ecat_axes = p.ecat_axes()
    blk_upper = {k.upper(): v for k, v in blk_lib.BLK.items()}

    # --- ST FB/FC 保留引脚名校验 (AutoShop 实测: ST FB/FC 中参数名为 EN / ENO 会触发 E0124 与FB定义不符)
    st_fbfc = {e['Caption'].upper() for e in ents if e['FileType'] in ('81', '82')}
    for fn_base in sorted(st_fbfc):
        rows = p.fb_rows(fn_base) or []
        for r in rows:
            pname = r['name'].decode('gbk', 'replace')
            if pname.upper() in ('EN', 'ENO'):
                errs.append(f'{fn_base}: ST 功能块/函数参数名 {pname} 为 AutoShop 保留使能引脚名，请改名(如 InEn)')

    # --- 逐文件操作数、成员链、枚举、软元件、数组边界检查
    for fn, lad in lads.items():
        extra_info = {}
        if fn.upper().endswith(('.FB', '.FC')):
            base = fn[:-3]
            rows = p.fb_rows(base) or []
            extra_info = {
                r['name'].decode('gbk', 'replace').upper(): _row_to_info(r, struct_names, enum_names)
                for r in rows
            }
        for eid, _t, tok, is_inst in PJ.operand_tokens(lad):
            if is_inst:
                if tok.upper() not in inst_fb:
                    errs.append(f'{fn} 元素{eid}: {tok}  (未登记的功能块实例)')
                continue
            err, _k, _wr = _validate_ld_operand(
                tok, env, extra_info, subs, struct_members, fb_members, PJ._RAW, enum_defs=enum_defs,
            )
            if err:
                errs.append(f'{fn} 元素{eid}: {tok}  ({err})')

    # --- 调用关系 / FB / FC / BLK 检查
    called, inst_use = set(), {}
    mc_warned = set()
    for fn, lad in lads.items():
        extra_info = {}
        if fn.upper().endswith(('.FB', '.FC')):
            rows = p.fb_rows(fn[:-3]) or []
            extra_info = {
                r['name'].decode('gbk', 'replace').upper(): _row_to_info(r, struct_names, enum_names)
                for r in rows
            }
        for e in lad['elements']:
            toks = PJ._split_tokens(e['text'].decode('gbk', 'replace'))
            if not toks:
                continue
            if e['type'] == M.INST and toks[0].upper() in ('CALL', 'CALLP') and len(toks) >= 2:
                tgt = toks[1].upper()
                if tgt in subs:
                    called.add(tgt)
                else:
                    errs.append(f'{fn} 元素{e["id"]}: CALL 的子程序 {toks[1]} 不存在')
            elif e['type'] == M.FB and toks[0].upper() == 'CALL_FB' and len(toks) >= 3:
                fbn, inst, pins = toks[1], toks[2], toks[3:]
                if fbn.upper() not in fbs:
                    errs.append(f'{fn} 元素{e["id"]}: 功能块 {fbn} 不存在')
                    continue
                if inst.upper() not in inst_fb:
                    errs.append(f'{fn} 元素{e["id"]}: 实例 {inst} 未登记')
                elif inst_fb[inst.upper()] != fbn.upper():
                    errs.append(f'{fn} 元素{e["id"]}: 实例 {inst} 是 {inst_fb[inst.upper()]} 的实例，不能用于 {fbn}')
                rows = p.fb_rows(fbn)
                if rows is not None:
                    pin_rows = [r for r in rows if r['usage'] in (1, 3)] + [r for r in rows if r['usage'] == 2]
                    if len(pins) != len(pin_rows):
                        errs.append(f'{fn} 元素{e["id"]}: CALL_FB {fbn} 引脚个数 {len(pins)} ≠ 接口 {len(pin_rows)}')
                    else:
                        for pr, arg in zip(pin_rows, pins):
                            if arg == '-':
                                continue
                            err, ainfo, wr = _validate_ld_operand_info(
                                arg, env, extra_info, subs, struct_members, fb_members, PJ._RAW, enum_defs=enum_defs,
                            )
                            if err:
                                continue
                            pinfo = _row_to_info(pr, struct_names, enum_names)
                            pname = pr['name'].decode('gbk', 'replace')
                            ak = ainfo['kind'] if ainfo else None
                            if pr['usage'] in (2, 3) and not wr:
                                errs.append(f'{fn} 元素{e["id"]}: CALL_FB {fbn} 输出/输入输出引脚 {pname} 不能接常量/只读项 {arg}')
                            elif not _kinds_compatible(pr['kind'], ak, pin_info=pinfo, arg_info=ainfo):
                                errs.append(f'{fn} 元素{e["id"]}: CALL_FB {fbn} 引脚 {pname} 与实参 {arg} 类型不兼容')
                inst_use.setdefault(inst.upper(), []).append(fn)
            elif e['type'] == M.FC and toks[0].upper() == 'CALL_FC' and len(toks) >= 2:
                fcn, pins = toks[1], toks[2:]
                if fcn.upper() not in fcs:
                    errs.append(f'{fn} 元素{e["id"]}: 函数 {fcn} 不存在')
                    continue
                rows = p.fb_rows(fcn)
                if rows is not None:
                    pin_rows = [r for r in rows if r['usage'] in (1, 3)] + [r for r in rows if r['usage'] == 2]
                    if len(pins) != len(pin_rows):
                        errs.append(f'{fn} 元素{e["id"]}: CALL_FC {fcn} 引脚个数 {len(pins)} ≠ 接口 {len(pin_rows)}')
                    else:
                        for pr, arg in zip(pin_rows, pins):
                            if arg == '-':
                                continue
                            err, ainfo, wr = _validate_ld_operand_info(
                                arg, env, extra_info, subs, struct_members, fb_members, PJ._RAW, enum_defs=enum_defs,
                            )
                            if err:
                                continue
                            pinfo = _row_to_info(pr, struct_names, enum_names)
                            pname = pr['name'].decode('gbk', 'replace')
                            ak = ainfo['kind'] if ainfo else None
                            if pr['usage'] in (2, 3) and not wr:
                                errs.append(f'{fn} 元素{e["id"]}: CALL_FC {fcn} 输出/输入输出引脚 {pname} 不能接常量/只读项 {arg}')
                            elif not _kinds_compatible(pr['kind'], ak, pin_info=pinfo, arg_info=ainfo):
                                errs.append(f'{fn} 元素{e["id"]}: CALL_FC {fcn} 引脚 {pname} 与实参 {arg} 类型不兼容')
            elif e['type'] == M.BLK:
                bname, args = toks[0], toks[1:]
                bdef = blk_upper.get(bname.upper())
                if bdef is not None:
                    _en, _w28, ins_p, outs_p = bdef
                    want_n = len(ins_p) + len(outs_p)
                    if len(args) != want_n:
                        errs.append(f'{fn} 元素{e["id"]}: BLK {bname} 引脚个数 {len(args)} ≠ 定义 {want_n}')
                    else:
                        for pname, arg in zip(outs_p, args[len(ins_p):]):
                            if arg == '-':
                                continue
                            err, _ak, wr = _validate_ld_operand(
                                arg, env, extra_info, subs, struct_members, fb_members, PJ._RAW, enum_defs=enum_defs,
                            )
                            if not err and not wr:
                                errs.append(f'{fn} 元素{e["id"]}: BLK {bname} 输出引脚 {pname} 不能接常量/只读项 {arg}')
                if bname.upper().startswith('MC_') and not ecat_axes and bname not in mc_warned:
                    mc_warned.add(bname)
                    warns.append(f'使用了轴控指令 {bname} 但工程未配置 EtherCAT 轴(AutoShop 编译可能报轴不存在)')
    for inst, fns in inst_use.items():
        if len(fns) > 1:
            warns.append(f'实例 {inst} 被多处调用: {fns}')

    # --- ST 语法、符号与子程序调用(ST 子程序 + ST 语言 FB/FC)
    raw_ok = lambda w: bool(_ST_RAW_RE.match(w)) or p._in_ecat(w)
    for fn, code in sts.items():
        st_env = env
        if fn.upper().endswith(('.FB', '.FC')):
            rows = p.fb_rows(fn[:-3]) or []
            st_env = {
                **env,
                **{r['name'].decode('gbk', 'replace').upper(): _row_to_info(r, struct_names, enum_names) for r in rows},
            }
        errs.extend(check_st(
            fn, code, st_env, subs, fbs, fcs, struct_members, fb_members,
            raw_ok, called_out=called, enum_defs=enum_defs,
        ))

    # --- 双线圈(全局 + FB/FC 内部)
    for op, fns in sorted(p.coils().items()):
        if len(fns) > 1:
            warns.append(f'双线圈输出 {op}: {fns}')
    for fn, op, cnt in p.local_coils():
        warns.append(f'双线圈输出(内部) {fn} {op}: {cnt} 处')

    # --- 子程序可达：MAIN 之外的子程序没被任何 LD/ST CALL 到
    for cap, fn in subs.items():
        if fn.upper() in ('MAIN.LD', 'MAIN.ST') or cap in called:
            continue
        warns.append(f'子程序 {fn} 没有被调用(AutoShop 可能不编译它)')
    return errs, warns


def main():
    import argparse
    import project as PJ
    ap = argparse.ArgumentParser(description='对 AutoShop 工程做内部静态编译检查')
    ap.add_argument('project_dir', help='工程目录路径')
    ap.add_argument('--strict', action='store_true', help='将双线圈等阻断警告也视为失败(退出码 1)')
    ap.add_argument('--real', action='store_true', help='离线检查通过后继续调用原生无头 AutoShop 编译器实编验证')
    ns = ap.parse_args()
    errs, warns = compile_project(PJ.Project(ns.project_dir))
    for w in warns:
        print('警告:', w)
    for e in errs:
        print('错误:', e)
    print(f'编译完成: {len(errs)} 个错误, {len(warns)} 个警告')
    bad = bool(errs) or (ns.strict and any('双线圈' in w for w in warns))
    if not bad and ns.real:
        import autoshop_compile
        rc = autoshop_compile.compile_project(ns.project_dir, keep_compile=False)
        tag = 'PASS' if rc['ok'] else 'FAIL'
        print(f'真实无头编译: [{tag}] ({rc["plc_model"]}) errors={rc["error_count"]} warnings={rc["warning_count"]} compiled={len(rc["compiled_files"])}')
        for e in rc['errors']:
            print('  ERR', f'[{e.get("code")}]' if e.get('code') else '', e.get('message', ''))
        if not rc['ok']:
            bad = True
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
