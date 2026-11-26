#!/usr/bin/env python3
"""Install this self-contained Noctalia plugin without root privileges or external project files."""
import argparse
from datetime import datetime
import importlib
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parent
ID = 'zek/zek-lyric'
FILES = ('plugin.toml','VERSION','LICENSE','README.md','backend.py','spectrum.py',
         'render_gradient.py','service.luau','widget.luau','lib','translations','CHANGELOG.md')


def data_home():
    value = os.environ.get('XDG_DATA_HOME','')
    return Path(value) if value and Path(value).is_absolute() else Path.home()/'.local/share'


def validate_package():
    """Validate the complete local payload before touching an installed copy."""
    for name in FILES:
        path = ROOT / name
        if not path.exists():
            raise RuntimeError('包不完整，缺少 ' + name)
        for item in [path, *path.rglob('*')] if path.is_dir() else [path]:
            if item.is_symlink():
                raise RuntimeError('发行包不能依赖符号链接：' + str(item))
    try:
        manifest = tomllib.loads((ROOT / 'plugin.toml').read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise RuntimeError('插件清单无效') from exc
    version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
    if manifest.get('id') != ID:
        raise RuntimeError('插件 ID 不匹配')
    if not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', version):
        raise RuntimeError('VERSION 必须使用 MAJOR.MINOR.PATCH')
    if manifest.get('version') != version:
        raise RuntimeError('VERSION 与 plugin.toml 版本不一致')
    required = ('lib/lyrics.luau', 'lib/panel.luau', 'lib/gradient.luau',
                'lib/spectrum.luau', 'translations/en.json', 'translations/zh-CN.json')
    for name in required:
        if not (ROOT / name).is_file():
            raise RuntimeError('包不完整，缺少 ' + name)
    return manifest


def check():
    validate_package()
    errors=[]
    if sys.version_info<(3,11): errors.append('需要 Python 3.11+')
    for name in ['noctalia','cava']:
        if not shutil.which(name): errors.append('缺少命令：'+name)
    try:
        import cairo
        import gi
        for library,version in [('Gio','2.0'),('Pango','1.0'),('PangoCairo','1.0')]:
            gi.require_version(library,version)
            importlib.import_module('gi.repository.'+library)
    except (ImportError,ValueError) as exc:
        errors.append('缺少 PyGObject/Pango/Cairo：'+str(exc))
    if shutil.which('noctalia'):
        result=subprocess.run(['noctalia','plugins','lint',str(ROOT)],check=False)
        if result.returncode: errors.append('Noctalia 插件检查未通过')
    if errors:
        raise RuntimeError('\n'.join(errors)+'\nArch 依赖：python python-gobject python-cairo pango cava noctalia')
    print('依赖及插件检查通过。')


def install(destination):
    validate_package()
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.is_symlink(): raise RuntimeError('目标是符号链接，请先手动处理：'+str(destination))
    backup=None
    with tempfile.TemporaryDirectory(prefix='.lyrics-install-',dir=destination.parent) as temp:
        staging=Path(temp)/'plugin';staging.mkdir()
        for name in FILES:
            source=ROOT/name
            if source.is_dir(): shutil.copytree(source,staging/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            else: shutil.copy2(source,staging/name)
        if destination.exists():
            if not destination.is_dir(): raise RuntimeError('目标不是目录')
            try: existing=tomllib.loads((destination/'plugin.toml').read_text())
            except (OSError,ValueError) as exc: raise RuntimeError('目标不是有效插件目录') from exc
            if existing.get('id')!=ID: raise RuntimeError('目标属于其他插件，已停止')
            backup_root=destination.parent.parent/'plugin-backups';backup_root.mkdir(exist_ok=True)
            backup=backup_root/('ZEK-lyric-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
            destination.rename(backup)
        try: staging.rename(destination)
        except OSError:
            if backup: backup.rename(destination)
            raise
    print('已安装：'+str(destination))
    if backup: print('旧版备份：'+str(backup))
    print('插件设置和组件布局保持原样。')


def main():
    parser=argparse.ArgumentParser(description='单独安装 Noctalia ZEK-lyric 插件 1.1.2')
    parser.add_argument('--check',action='store_true',help='只检查依赖和插件')
    parser.add_argument('--enable',action='store_true',help='安装后通过 Noctalia IPC 启用')
    args=parser.parse_args()
    try:
        check()
        if args.check:return 0
        install(data_home()/'noctalia/plugins/ZEK-lyric')
        if args.enable:
            result=subprocess.run(['noctalia','msg','plugins','enable',ID],check=False)
            if result.returncode:
                print('安装已完成，但未能连接 Noctalia；请在插件设置中手动启用。',file=sys.stderr)
                return 1
        print('在 Noctalia 中启用“ZEK-lyric”，从桌面小组件编辑器添加 lyrics。升级后禁用再启用插件以重载。')
        return 0
    except (OSError,RuntimeError) as exc:
        print(str(exc),file=sys.stderr);return 1

if __name__=='__main__':
    raise SystemExit(main())
