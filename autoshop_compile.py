"""Headless native AutoShop compiler wrapper (ZERO GUI).

Calls AutoShop's own x86 compiler DLLs (H530SysResMgr.dll, STCompiler.dll,
H530Converter.dll, Parser.dll, etc.) via `autoshop_compile.exe` to compile any
`.hcp` project directory and return structured Chinese error/warning diagnostics.

Usage:
    python autoshop_compile.py <project_dir_or_hcp> [--json] [--axes Axis0,Axis1] [--keep-compile]
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import hcp_crypt

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_EXE = os.path.join(HERE, 'autoshop_compile.exe')
DEFAULT_CS = os.path.join(HERE, 'autoshop_compile.cs')
DEFAULT_AUTOSHOP_DIR = os.environ.get('AUTOSHOP_DIR', r'D:\Inovance Control\AutoShop')
CSC_PATH = r'C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe'


def ensure_exe(rebuild=False):
    """Ensure 32-bit autoshop_compile.exe exists (compiles from .cs if needed)."""
    if rebuild or not os.path.isfile(DEFAULT_EXE):
        if not os.path.isfile(CSC_PATH):
            raise RuntimeError(f'32-bit C# compiler not found: {CSC_PATH}')
        cmd = [CSC_PATH, '/nologo', '/platform:x86', '/unsafe',
               f'/out:{DEFAULT_EXE}', DEFAULT_CS]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f'Failed to build autoshop_compile.exe:\n{r.stdout}\n{r.stderr}')
    return DEFAULT_EXE


def _find_hcp(path):
    path = os.path.abspath(path)
    if os.path.isfile(path) and path.lower().endswith('.hcp'):
        return path, os.path.dirname(path)
    if os.path.isdir(path):
        hcps = glob.glob(os.path.join(path, '*.hcp'))
        if len(hcps) == 1:
            return hcps[0], path
        if len(hcps) > 1:
            # prefer matching directory name
            base = os.path.basename(path) + '.hcp'
            for h in hcps:
                if os.path.basename(h).lower() == base.lower():
                    return h, path
            return hcps[0], path
        raise FileNotFoundError(f'No .hcp file found in directory: {path}')
    raise FileNotFoundError(f'Path not found: {path}')


def compile_project(path, autoshop_dir=None, axes=None, keep_compile=True, timeout=60):
    """Compile an AutoShop project headlessly via native DLLs.

    Returns dict:
        {
            'ok': bool,
            'error_count': int,
            'warning_count': int,
            'plc_model': str,
            'hardware_file': str,
            'errors': list[dict],
            'warnings': list[dict],
            'messages': list[dict],
            'compiled_files': list[str],
            'project_dir': str,
            'hcp_path': str,
        }
    """
    exe = ensure_exe(rebuild=False)
    hcp_path, prj_dir = _find_hcp(path)
    as_dir = autoshop_dir or DEFAULT_AUTOSHOP_DIR

    # Always compile inside a clean ASCII temporary working copy so the user's
    # source project files are never mutated (AutoShop's compiler may re-save
    # legacy .LD files in-place and StLang.exe prefers ASCII temp paths).
    t0 = time.perf_counter()
    tmp_root = tempfile.mkdtemp(prefix='as_cmp_')
    work_dir = os.path.join(tmp_root, 'prj')
    tmp_xml = os.path.join(tmp_root, 'project.xml')
    compile_dir = os.path.join(work_dir, 'Compile')

    try:
        try:
            shutil.copytree(prj_dir, work_dir, ignore=shutil.ignore_patterns('Compile', 'Temp', 'STTemp', 'BackUP'))
            with open(hcp_path, 'rb') as fp:
                raw = fp.read()
        except (PermissionError, shutil.Error, OSError) as e:
            return {
                'ok': False,
                'error_count': 1,
                'warning_count': 0,
                'plc_model': '',
                'hardware_file': '',
                'errors': [{
                    'code': 'LOCKED',
                    'file': os.path.basename(hcp_path),
                    'message': f'工程文件正被其他程序(如 AutoShop)打开占用，请先在 AutoShop 中关闭工程后再编译: {e}',
                }],
                'warnings': [],
                'messages': [],
                'stats': '',
                'elapsed_ms': round((time.perf_counter() - t0) * 1000, 1),
                'compiled_files': [],
                'project_dir': prj_dir,
                'hcp_path': hcp_path,
            }
        os.makedirs(os.path.join(work_dir, 'Temp'), exist_ok=True)
        os.makedirs(os.path.join(work_dir, 'STTemp'), exist_ok=True)
        dec = hcp_crypt.decrypt(raw)
        with open(tmp_xml, 'wb') as f:
            f.write(dec)

        cmd = [exe, tmp_xml, work_dir, '--autoshop-dir', as_dir, '--json']
        if axes is None:
            ecat_path = os.path.join(work_dir, 'EtherCat.dat')
            if os.path.isfile(ecat_path):
                try:
                    import project as _pj
                    with open(ecat_path, 'rb') as ef:
                        axes = _pj.extract_ecat_axes(ef.read())
                except Exception:
                    axes = None
        if axes:
            axis_str = ','.join(axes) if isinstance(axes, (list, tuple)) else str(axes)
            cmd.extend(['--axes', axis_str])

        proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=timeout)
        out_line = ''
        for line in reversed(proc.stdout.splitlines()):
            s = line.strip()
            if s.startswith('{') and s.endswith('}'):
                out_line = s
                break
        if not out_line:
            return {
                'ok': False,
                'error_count': 1,
                'warning_count': 0,
                'plc_model': '',
                'hardware_file': '',
                'errors': [{'code': 'INTERNAL', 'file': '', 'message': proc.stderr.strip() or proc.stdout.strip() or f'exit={proc.returncode}'}],
                'warnings': [],
                'messages': [],
                'compiled_files': [],
                'project_dir': prj_dir,
                'hcp_path': hcp_path,
            }

        data = json.loads(out_line)
        msgs = data.get('messages', [])
        errors = [m for m in msgs if (m.get('type') == 1 and (m.get('code') or not str(m.get('message', '')).startswith('统计'))) or str(m.get('code', '')).startswith('E')]
        warnings = [m for m in msgs if str(m.get('code', '')).startswith('W')]
        if data.get('internal_error'):
            errors.append({'code': 'INTERNAL', 'file': '', 'message': data['internal_error']})

        compiled_files = []
        if os.path.isdir(compile_dir):
            for root, _, files in os.walk(compile_dir):
                for fn in sorted(files):
                    rel = os.path.relpath(os.path.join(root, fn), compile_dir)
                    compiled_files.append(rel)
            if keep_compile:
                dst_compile = os.path.join(prj_dir, 'Compile')
                if os.path.isdir(dst_compile):
                    shutil.rmtree(dst_compile, ignore_errors=True)
                shutil.copytree(compile_dir, dst_compile)

        stat_lines = [str(m.get('message', '')).strip() for m in msgs
                      if str(m.get('message', '')).strip().startswith('统计')]
        stats_str = ' | '.join(stat_lines)

        return {
            'ok': bool(data.get('ok')) and len(errors) == 0,
            'error_count': len(errors),
            'warning_count': len(warnings),
            'plc_model': data.get('plc_model', ''),
            'hardware_file': data.get('hardware_file', ''),
            'errors': errors,
            'warnings': warnings,
            'messages': msgs,
            'stats': stats_str,
            'elapsed_ms': round((time.perf_counter() - t0) * 1000, 1),
            'compiled_files': compiled_files,
            'project_dir': prj_dir,
            'hcp_path': hcp_path,
        }
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description='Headless native AutoShop compiler CLI (no GUI)')
    ap.add_argument('target', nargs='?', help='Project directory or .hcp file')
    ap.add_argument('--autoshop-dir', default=DEFAULT_AUTOSHOP_DIR)
    ap.add_argument('--axes', default='', help='Comma-separated motion axis names (optional)')
    ap.add_argument('--json', action='store_true', help='Output JSON')
    ap.add_argument('--clean', action='store_true', help='Remove Compile/ output after checking')
    ap.add_argument('--rebuild-exe', action='store_true', help='Rebuild autoshop_compile.exe from .cs')
    args = ap.parse_args()

    if args.rebuild_exe:
        exe = ensure_exe(rebuild=True)
        print(f'Built: {exe}')
        if not args.target:
            return 0

    if not args.target:
        ap.error('target project directory or .hcp file is required')

    axes = [a.strip() for a in args.axes.split(',') if a.strip()] if args.axes else None
    res = compile_project(args.target, autoshop_dir=args.autoshop_dir, axes=axes,
                          keep_compile=not args.clean)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        status = 'PASS' if res['ok'] else 'FAIL'
        extra = f"  {res['stats']}" if res.get('stats') else ''
        ms = f" ({res.get('elapsed_ms', 0):.0f}ms)" if 'elapsed_ms' in res else ''
        print(f"[{status}] {os.path.basename(res['hcp_path'])} ({res['plc_model']}) "
              f"errors={res['error_count']} warnings={res['warning_count']} "
              f"compiled={len(res['compiled_files'])}{ms}{extra}")
        for e in res['errors']:
            print(f"  ERR  [{e.get('code','')}] {e.get('message','')}")
        for w in res['warnings']:
            print(f"  WARN [{w.get('code','')}] {w.get('message','')}")
    return 0 if res['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
