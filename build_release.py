#!/usr/bin/env python3
"""Build a reproducible, self-contained Noctalia plugin release."""
import argparse
import gzip
import hashlib
from pathlib import Path
import tarfile

import install

ROOT = Path(__file__).resolve().parent
EXTRA_FILES = ('install.py', 'install.sh', 'build_release.py', 'tests')


def build(output):
    manifest = install.validate_package()
    name = 'ZEK-lyric-' + manifest['version']
    files = []
    for entry in (*install.FILES, *EXTRA_FILES):
        source = ROOT / entry
        if not source.exists():
            raise RuntimeError('发行文件缺失：' + entry)
        for path in sorted(source.rglob('*')) if source.is_dir() else [source]:
            relative = path.relative_to(ROOT)
            if '__pycache__' in relative.parts or path.suffix in ('.pyc', '.pyo'):
                continue
            if path.is_symlink():
                raise RuntimeError('发行包不能包含符号链接：' + str(relative))
            if path.is_file():
                files.append((path, relative))
    output.mkdir(parents=True, exist_ok=True)
    archive = output / (name + '.tar.gz')
    with archive.open('wb') as target:
        with gzip.GzipFile(filename='', mode='wb', fileobj=target, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode='w') as package:
                for path, relative in sorted(files):
                    info = package.gettarinfo(str(path), arcname=str(Path(name) / relative))
                    info.uid = info.gid = info.mtime = 0
                    info.uname = info.gname = ''
                    info.mode = 0o755 if relative.as_posix() == 'install.sh' else 0o644
                    with path.open('rb') as content:
                        package.addfile(info, content)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + '.sha256').write_text(
        digest + '  ' + archive.name + '\n', encoding='utf-8')
    return archive


def main():
    parser = argparse.ArgumentParser(description='构建独立 Noctalia ZEK-lyric 发行包')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    print(build(args.output.resolve()))


if __name__ == '__main__':
    main()
