import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('plugin_install',ROOT/'install.py')
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)

class InstallTests(unittest.TestCase):
    def test_install_and_update_preserves_other_plugins(self):
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp);destination=data/'noctalia/plugins/ZEK-lyric'
            other=destination.parent/'other';other.mkdir(parents=True);(other/'keep').write_text('safe')
            installer.install(destination)
            self.assertTrue((destination/'backend.py').is_file())
            self.assertTrue((destination/'lib/panel.luau').is_file())
            self.assertFalse((destination/'install.py').exists())
            (destination/'old-marker').write_text('backup')
            installer.install(destination)
            backups=list((data/'noctalia/plugin-backups').iterdir())
            self.assertEqual(len(backups),1)
            self.assertEqual((backups[0]/'old-marker').read_text(),'backup')
            self.assertFalse((destination/'old-marker').exists())
            self.assertEqual((other/'keep').read_text(),'safe')

    def test_rejects_other_plugin_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/'target';target.mkdir();(target/'plugin.toml').write_text('id="other/plugin"')
            with self.assertRaises(RuntimeError):installer.install(target)
            link=Path(tmp)/'link';link.symlink_to(target)
            with self.assertRaises(RuntimeError):installer.install(link)
            self.assertEqual((target/'plugin.toml').read_text(),'id="other/plugin"')

    def test_absolute_xdg_and_relative_fallback(self):
        with patch.dict(os.environ,{'XDG_DATA_HOME':'/tmp/lyrics-data'}):
            self.assertEqual(installer.data_home(),Path('/tmp/lyrics-data'))
        with patch.dict(os.environ,{'XDG_DATA_HOME':'relative'}):
            self.assertEqual(installer.data_home(),Path.home()/'.local/share')

    def test_runtime_files_have_no_repository_imports(self):
        for name in installer.FILES:
            path=ROOT/name
            for file in path.rglob('*') if path.is_dir() else [path]:
                if file.suffix in ('.py','.luau'):
                    text=file.read_text()
                    self.assertNotIn('/home/zek/',text)
