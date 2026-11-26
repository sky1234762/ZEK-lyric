import hashlib
import importlib.util
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('release_builder', ROOT / 'build_release.py')
builder = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(ROOT))
try:
    spec.loader.exec_module(builder)
finally:
    sys.path.pop(0)


class ReleaseTests(unittest.TestCase):
    def test_reproducible_archive_installs_without_source_tree(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            archive = builder.build(directory / 'a')
            second = builder.build(directory / 'b')
            self.assertEqual(archive.read_bytes(), second.read_bytes())
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            self.assertEqual(archive.with_name(archive.name + '.sha256').read_text(),
                             digest + '  ' + archive.name + '\n')
            with tarfile.open(archive) as package:
                self.assertFalse(any('__pycache__' in entry.name for entry in package))
                package.extractall(directory / 'unpacked', filter='data')
            source = next((directory / 'unpacked').iterdir())
            result = subprocess.run([sys.executable, '-c',
                'from pathlib import Path; import install; install.install(Path("../installed"))'],
                cwd=source, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            installed = source.parent / 'installed'
            self.assertTrue((installed / 'plugin.toml').is_file())
            self.assertTrue((installed / 'lib/lyrics.luau').is_file())
            self.assertTrue((source / 'install.sh').stat().st_mode & 0o111)

    def test_invalid_package_never_replaces_existing_installation(self):
        import shutil
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            source = directory / 'source'
            shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns('dist', '__pycache__'))
            target = directory / 'installed'
            builder.install.install(target)
            marker = target / 'keep'
            marker.write_text('old installation')
            with patch.object(builder.install, 'ROOT', source):
                (source / 'VERSION').write_text('9.9.9')
                with self.assertRaisesRegex(RuntimeError, '版本不一致'):
                    builder.install.install(target)
                self.assertEqual(marker.read_text(), 'old installation')
                (source / 'VERSION').write_text((ROOT / 'VERSION').read_text())
                (source / 'lib/lyrics.luau').unlink()
                with self.assertRaisesRegex(RuntimeError, '包不完整'):
                    builder.install.install(target)
                self.assertTrue(marker.exists())
