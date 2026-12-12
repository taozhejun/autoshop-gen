"""AutoShopGen 离线工程生成器 + 无头原生编译器 MCP Server (标准 stdio JSON-RPC 2.0, 零外部依赖)。

启动方式:
    python mcp_server.py

暴露 7 个工具:
  1. autoshop_build_project   — 按需求 JSON 生成或增量改造 AutoShop 工程(支持可选无头真编验证)
  2. autoshop_compile_check   — 离线静态编译检查 + 整工程结构自检
  3. autoshop_real_compile    — 调用本机 AutoShop 原生 DLL 无头全工程编译(零 GUI)
  4. autoshop_inspect_project — 检查已有 .hcp 工程的机型/POU/变量/结构体/枚举/FB/FC/实例/轴/系统与通信配置/软元件注释
  5. autoshop_export_spec     — 将已有 AutoShop 工程逆向导出为结构化 JSON 骨架(含变量/配置/注释/ST源码/接口)
  6. autoshop_search_blks     — 查询 141 条 H5U/Easy 官方 BLK 指令引脚签名
  7. autoshop_list_models     — 列出本机 AutoShop 已安装的 PLC 机型 DLL 列表
"""
import glob
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import autoshop_compile
import autoshop_ld
import blk_lib
import compile_check
import gdt_file
import mon_file
import project as PJ
import spec_build
import st_file
import sys_config

SERVER_INFO = {
    'name': 'autoshop-gen',
    'version': '2.0.0',
}
PROTOCOL_VERSION = '2024-11-05'

TOOLS = [
    {
        'name': 'autoshop_build_project',
        'description': '按 JSON 需求对象或 JSON 文件路径生成/增量改造汇川 AutoShop H5U/H6U/Easy PLC 工程，并执行离线静态检查与可选真实无头编译验证。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'spec': {'type': 'object', 'description': '需求 JSON 对象(与 spec_path 二选一)'},
                'spec_path': {'type': 'string', 'description': '需求 JSON 文件路径(与 spec 二选一)'},
                'out_dir': {'type': 'string', 'description': '输出工程目录绝对路径'},
                'rebuild': {'type': 'boolean', 'description': '目标工程已存在时是否先删除重建(默认 false)'},
                'plc_model': {'type': 'string', 'description': '可选覆盖 PLC 机型(如 H6UA8 / H5U / H5U-A8 / E511-40 / E321-40)'},
                'base_project': {'type': 'string', 'description': '可选已有工程目录(进入增量改造模式)'},
                'allow_double_coil': {'type': 'boolean', 'description': '是否允许双线圈仅作警告(默认 false)'},
                'real_compile': {'type': 'boolean', 'description': '生成后是否调用真实无头 AutoShop 编译器实编验证(默认 false)'},
            },
            'required': ['out_dir'],
        },
    },
    {
        'name': 'autoshop_compile_check',
        'description': '对 AutoShop 工程目录执行离线静态编译检查(LD/ST 语法、符号、数组边界、枚举、FB/FC/BLK 引脚与双线圈)及整工程二进制结构自检。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'project_dir': {'type': 'string', 'description': 'AutoShop 工程目录路径'},
            },
            'required': ['project_dir'],
        },
    },
    {
        'name': 'autoshop_real_compile',
        'description': '纯无头调用本机 AutoShop 原生编译器 DLL + StLang.exe 全工程编译(零 GUI/零弹窗)，返回结构化中文字段错误/警告列表与编译产物。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'path': {'type': 'string', 'description': 'AutoShop 工程目录或 .hcp 文件路径'},
                'axes': {
                    'type': 'array', 'items': {'type': 'string'},
                    'description': '可选运动轴名称列表(省略时自动从 EtherCat.dat 提取)',
                },
                'keep_compile': {'type': 'boolean', 'description': '是否将 Compile/ 产物写回原工程目录(默认 false)'},
                'autoshop_dir': {'type': 'string', 'description': '可选 AutoShop 安装目录(默认 D:\\Inovance Control\\AutoShop)'},
            },
            'required': ['path'],
        },
    },
    {
        'name': 'autoshop_inspect_project',
        'description': '读取并汇总已有 AutoShop 工程的 PLC 机型、POU 清单、全局变量(含一维/二维数组、结构体、枚举)、结构体/枚举定义、FB/FC 接口与实例、EtherCAT 轴、系统参数/串口/CAN 配置及软元件注释表。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'project_dir': {'type': 'string', 'description': 'AutoShop 工程目录路径'},
            },
            'required': ['project_dir'],
        },
    },
    {
        'name': 'autoshop_export_spec',
        'description': '将已有 AutoShop 工程逆向导出为结构化 JSON 骨架（包含 plc_model、sys_config、port_config、device_comments、enums、vars、instances、ST 源码与 FB/FC 接口），便于二次修改或增量生成。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'project_dir': {'type': 'string', 'description': 'AutoShop 工程目录路径'},
            },
            'required': ['project_dir'],
        },
    },
    {
        'name': 'autoshop_search_blks',
        'description': '按关键词或前缀检索 141 条 H5U/Easy 官方 BLK 指令引脚签名表(如 MC_、TCP_、TON、PID、EIP_)。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'query': {'type': 'string', 'description': '搜索关键词(留空返回全部数量及分类概览)'},
                'limit': {'type': 'integer', 'description': '最多返回条数(默认 30)'},
            },
        },
    },
    {
        'name': 'autoshop_list_models',
        'description': '列出本机 AutoShop 安装目录 device/ 下所有可用的 PLC 机型名称与 DLL 文件。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'autoshop_dir': {'type': 'string', 'description': '可选 AutoShop 安装目录'},
                'filter': {'type': 'string', 'description': '可选机型关键词过滤(如 H5U / H6U / E511 / E321)'},
            },
        },
    },
]


def _handle_build_project(args):
    spec = args.get('spec')
    spec_path = args.get('spec_path')
    if spec is None and not spec_path:
        raise ValueError('必须提供 spec 或 spec_path 之一')
    base_dir = HERE
    if spec is None:
        sp = os.path.abspath(spec_path)
        base_dir = os.path.dirname(sp)
        with open(sp, encoding='utf-8') as f:
            spec = json.load(f)
    dst = os.path.abspath(args['out_dir'])
    if os.path.exists(dst):
        if not args.get('rebuild'):
            raise FileExistsError(f'目标目录已存在(如需重建请传 rebuild=true): {dst}')
        if not spec_build._is_safe_rebuild_target(dst):
            raise ValueError(f'出于安全保护，rebuild 仅允许覆盖 生成\\ 下或已包含 *.hcp 的工程目录: {dst}')
        shutil.rmtree(dst)
    p = spec_build.build(
        spec, dst, base_dir=base_dir,
        base_project=args.get('base_project'),
        allow_double_coil=bool(args.get('allow_double_coil', False)),
        plc_model=args.get('plc_model'),
    )
    q = PJ.Project(dst)
    errs, warns = q.compile()
    verify_issues = PJ.verify(dst)
    result = {
        'ok': len(errs) == 0 and len(verify_issues) == 0,
        'project_dir': dst,
        'hcp_path': q.hcp_path,
        'plc_model': q.man.top('GCMModal') or '',
        'log': p.log,
        'static_errors': errs,
        'static_warnings': warns,
        'verify_issues': verify_issues,
    }
    if args.get('real_compile'):
        rc = autoshop_compile.compile_project(dst, keep_compile=True)
        result['real_compile'] = rc
        result['ok'] = result['ok'] and bool(rc.get('ok'))
    return result


def _handle_compile_check(args):
    prj_dir = os.path.abspath(args['project_dir'])
    q = PJ.Project(prj_dir)
    errs, warns = compile_check.compile_project(q)
    verify_issues = PJ.verify(prj_dir)
    return {
        'ok': len(errs) == 0 and len(verify_issues) == 0,
        'project_dir': prj_dir,
        'plc_model': q.man.top('GCMModal') or '',
        'errors': errs,
        'warnings': warns,
        'verify_issues': verify_issues,
    }


def _handle_real_compile(args):
    return autoshop_compile.compile_project(
        args['path'],
        autoshop_dir=args.get('autoshop_dir'),
        axes=args.get('axes'),
        keep_compile=bool(args.get('keep_compile', False)),
    )


def _handle_inspect_project(args):
    prj_dir = os.path.abspath(args['project_dir'])
    q = PJ.Project(prj_dir)
    ents = q.man.entries()
    pous = [
        {'caption': e['Caption'], 'file': e['FileName'], 'file_type': e['FileType'], 'prog_type': e['ProgType']}
        for e in ents if e['FileType'] in ('1', '45', '46', '80', '81', '82', '31', '89')
    ]
    gvars = []
    for v in q.vt.vars:
        info = {
            'name': v['name'].decode('gbk', 'replace'),
            'type_code': v['a'],
            'init': v['val'].decode('gbk', 'replace'),
            'retain': (v['m1'] == 0x102),
            'addr': v['addr'].decode('gbk', 'replace'),
            'comment': v['cm'].decode('gbk', 'replace'),
        }
        if 'stype' in v:
            info['stype'] = v['stype'].decode('gbk', 'replace')
        if 'arr' in v:
            info['arr'] = {'elem_code': v['arr'][2], 'count': v['arr'][3]}
        if 'arr_2d' in v and v['arr_2d'][0]:
            info['dims'] = [v['arr_2d'][1], v['arr_2d'][2]]
        gvars.append(info)
    insts = [
        {'name': x.name.decode('gbk', 'replace'), 'fb': x.fb.decode('gbk', 'replace')}
        for x in q.fbi.records
    ]
    sys_cfg_info = None
    sdt_path = os.path.join(prj_dir, 'Config.sdt')
    if os.path.isfile(sdt_path):
        try:
            sys_cfg_info = sys_config.SysConfig.load(sdt_path).summary()
        except Exception:
            pass
    port_cfg_info = None
    port_path = os.path.join(prj_dir, 'PortConfig.cfg')
    if os.path.isfile(port_path):
        try:
            port_cfg_info = sys_config.PortConfig.load(port_path).summary()
        except Exception:
            pass
    dev_comments = []
    gdt_path = os.path.join(prj_dir, 'VarList.gdt')
    if os.path.isfile(gdt_path):
        try:
            dev_comments = gdt_file.GdtTable.load(gdt_path).items
        except Exception:
            pass
    watch_table = []
    mon_path = os.path.join(prj_dir, 'MAIN.mon')
    if os.path.isfile(mon_path):
        try:
            watch_table = mon_file.MonTable.load(mon_path).active_items()
        except Exception:
            pass
    return {
        'project_dir': prj_dir,
        'hcp_path': q.hcp_path,
        'plc_model': q.man.top('GCMModal') or '',
        'hardware_file': q.man.top('HardwareFile') or '',
        'pous': pous,
        'vars': gvars,
        'instances': insts,
        'enums': {k: [{'name': m[0], 'value': m[1], 'comment': m[2]} for m in ms] for k, ms in q.enum_defs().items()},
        'ecat_axes': sorted(q.ecat_axes()),
        'sys_config': sys_cfg_info,
        'port_config': port_cfg_info,
        'device_comments': dev_comments,
        'watch_table': watch_table,
    }


def _handle_export_spec(args):
    prj_dir = os.path.abspath(args['project_dir'])
    info = _handle_inspect_project({'project_dir': prj_dir})
    q = PJ.Project(prj_dir)
    out = {
        'name': os.path.splitext(os.path.basename(q.hcp_path))[0],
        'plc_model': info['plc_model'],
        'sys_config': info['sys_config'],
        'port_config': info['port_config'],
        'device_comments': [
            {k: it[k] for k in ('address', 'name', 'comment') if it.get(k)}
            for it in info['device_comments']
        ],
        'watch_table': info['watch_table'],
        'enums': [{'name': k, 'members': ms} for k, ms in info['enums'].items()],
        'vars': info['vars'],
        'instances': info['instances'],
        'st_pous': [],
        'fbs': [],
        'fcs': [],
    }
    for e in q.man.entries():
        fn = e['FileName']
        fp = os.path.join(prj_dir, fn)
        if not os.path.isfile(fp):
            continue
        ft = e['FileType']
        if ft == '80':
            with open(fp, 'rb') as f:
                raw_code = st_file.parse_st(f.read())['code']
            code = raw_code.decode('gbk', 'replace') if isinstance(raw_code, bytes) else str(raw_code)
            out['st_pous'].append({'caption': e['Caption'], 'file': fn, 'prog_type': e['ProgType'], 'code': code})
        elif ft in ('45', '46', '81', '82'):
            ext = fn.rsplit('.', 1)[1].upper()
            with open(fp, 'rb') as f:
                parsed = autoshop_ld.parse(f.read(), ext)
            rows = [
                {
                    'name': r['name'].decode('gbk', 'replace'),
                    'usage': r['usage'],
                    'kind': r['kind'],
                    'type_str': r['type_str'].decode('gbk', 'replace'),
                    'comment': r['comment'].decode('gbk', 'replace'),
                }
                for r in parsed.get('rows', [])
            ]
            item = {'name': e['Caption'], 'lang': parsed.get('body_kind', 'LD'), 'vars': rows}
            if parsed.get('body_kind') == 'ST':
                sc = parsed.get('st_code', b'')
                item['code'] = sc.decode('gbk', 'replace') if isinstance(sc, bytes) else str(sc)
            (out['fbs'] if ext == 'FB' else out['fcs']).append(item)
    return out


def _handle_search_blks(args):
    query = (args.get('query') or '').strip().upper()
    limit = int(args.get('limit') or 30)
    items = []
    for name, entry in sorted(blk_lib.BLK.items()):
        if not query or query in name.upper():
            en_pin, _code, ins, outs = entry
            items.append({'name': name, 'en_pin': en_pin, 'inputs': list(ins), 'outputs': list(outs)})
    return {
        'total_catalog': len(blk_lib.BLK),
        'matched': len(items),
        'items': items[:limit],
    }


def _handle_list_models(args):
    import hcp_tool
    as_dir = args.get('autoshop_dir') or autoshop_compile.DEFAULT_AUTOSHOP_DIR
    filt = (args.get('filter') or '').strip().upper()
    rev_aliases = {}
    for alias, internal in hcp_tool.PLC_MODEL_ALIASES.items():
        rev_aliases.setdefault(internal.upper(), []).append(alias)
    dev_dir = os.path.join(as_dir, 'device')
    models = []
    if os.path.isdir(dev_dir):
        for p in sorted(glob.glob(os.path.join(dev_dir, '*.dll'))):
            fn = os.path.basename(p)
            stem = os.path.splitext(fn)[0]
            aliases = rev_aliases.get(stem.upper(), [])
            if not filt or filt in stem.upper() or any(filt in a for a in aliases):
                item = {'model': stem, 'hardware_file': fn}
                if aliases:
                    item['aliases'] = aliases
                models.append(item)
    return {
        'autoshop_dir': as_dir,
        'count': len(models),
        'models': models,
        'aliases': hcp_tool.PLC_MODEL_ALIASES,
    }


HANDLERS = {
    'autoshop_build_project': _handle_build_project,
    'autoshop_compile_check': _handle_compile_check,
    'autoshop_real_compile': _handle_real_compile,
    'autoshop_inspect_project': _handle_inspect_project,
    'autoshop_export_spec': _handle_export_spec,
    'autoshop_search_blks': _handle_search_blks,
    'autoshop_list_models': _handle_list_models,
}


def _send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + '\n')
    sys.stdout.flush()


def handle_request(req):
    req_id = req.get('id')
    method = req.get('method', '')
    params = req.get('params') or {}

    if method == 'initialize':
        return {
            'jsonrpc': '2.0', 'id': req_id,
            'result': {
                'protocolVersion': PROTOCOL_VERSION,
                'capabilities': {'tools': {}},
                'serverInfo': SERVER_INFO,
            },
        }
    if method == 'notifications/initialized':
        return None
    if method == 'ping':
        return {'jsonrpc': '2.0', 'id': req_id, 'result': {}}
    if method == 'tools/list':
        return {'jsonrpc': '2.0', 'id': req_id, 'result': {'tools': TOOLS}}
    if method == 'tools/call':
        tname = params.get('name', '')
        targs = params.get('arguments') or {}
        fn = HANDLERS.get(tname)
        if fn is None:
            return {
                'jsonrpc': '2.0', 'id': req_id,
                'error': {'code': -32601, 'message': f'Unknown tool: {tname}'},
            }
        try:
            res = fn(targs)
            return {
                'jsonrpc': '2.0', 'id': req_id,
                'result': {
                    'content': [{'type': 'text', 'text': json.dumps(res, ensure_ascii=False, indent=2)}],
                    'isError': False,
                },
            }
        except Exception as e:
            return {
                'jsonrpc': '2.0', 'id': req_id,
                'result': {
                    'content': [{'type': 'text', 'text': json.dumps({'error': f'{type(e).__name__}: {e}'}, ensure_ascii=False)}],
                    'isError': True,
                },
            }
    if req_id is None:
        return None
    return {'jsonrpc': '2.0', 'id': req_id, 'error': {'code': -32601, 'message': f'Method not found: {method}'}}


def main():
    if hasattr(sys.stdin, 'reconfigure'):
        sys.stdin.reconfigure(encoding='utf-8')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as e:
            _send({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': str(e)}})
            continue
        resp = handle_request(req)
        if resp is not None:
            _send(resp)


if __name__ == '__main__':
    main()
