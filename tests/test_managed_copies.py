"""Protect installed executable copies against customization and unsafe paths."""
import json
import os
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/lib'))
from lucid_release import digest
from managed_copies import Copies


class CopyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.root, self.bundle = base / 'system', base / 'bundle'
        (self.bundle / 'config/update').mkdir(parents=True)
        (self.bundle / 'scripts').mkdir()
        source = self.bundle / 'scripts/launcher'
        source.write_text('new code')
        self.target = self.root / 'usr/local/bin/launcher'
        self.target.parent.mkdir(parents=True)
        self.target.write_text('old code')
        self.target.chmod(0o755)
        self.backup = base / 'backup'
        inventory = {'schema': 1, 'files': {'usr/local/bin/launcher': dict(
            source='scripts/launcher', mode=0o755, baselines=[digest(self.target)])}}
        (self.bundle / 'config/update/managed-copies.json').write_text(json.dumps(inventory))
        self.copies = Copies(self.bundle, self.root, owner=os.getuid())

    def test_verified_refresh_is_repeatable_and_retains_backup(self):
        self.assertEqual(self.copies.inspect()['paths'][0]['state'], 'eligible')
        self.assertFalse(self.backup.exists())
        result = self.copies.apply(self.backup)
        self.assertEqual(result['paths'][0]['state'], 'updated')
        self.assertEqual((self.backup / 'usr/local/bin/launcher').read_text(), 'old code')
        self.assertEqual(self.target.read_text(), 'new code')
        self.assertEqual(self.copies.apply(self.backup)['paths'][0]['state'], 'current')

    def test_customized_and_symlinked_paths_block_without_mutation(self):
        self.target.write_text('custom code')
        self.assertEqual(self.copies.apply(self.backup)['state'], 'conflict')
        self.assertEqual(self.target.read_text(), 'custom code')
        self.assertFalse(self.backup.exists())
        self.target.unlink()
        self.target.symlink_to('/missing/personal')
        self.assertEqual(self.copies.apply(self.backup)['state'], 'conflict')
        self.assertTrue(self.target.is_symlink())

    def test_actual_setup_library_mode_is_accepted_and_preserved_on_refresh(self):
        project = Path(__file__).resolve().parents[1]
        relative = 'usr/local/lib/aska/session.sh'
        target = self.root / relative
        # Execute setup's actual single install statement in a temporary root.
        # This checks manifest/setup wiring, not a duplicated test-only mode.
        statement = next(line.strip() for line in (project / 'scripts/modules/desktop.sh').read_text().splitlines()
                         if line.strip().startswith('install ') and 'scripts/session/aska-session.sh' in line)
        statement = statement.replace('/' + relative, '"$TEST_SYSTEM/' + relative + '"')
        subprocess.run(['bash', '-c', statement], check=True,
                       env={**os.environ, 'project_dir': str(project), 'TEST_SYSTEM': str(self.root)})
        actual_mode = target.stat().st_mode & 0o777
        copies = Copies(project, self.root, owner=os.getuid())
        result = copies.inspect()
        item = next(item for item in result['paths'] if item['path'] == str(target))
        self.assertEqual(item['state'], 'current', item)
        self.assertEqual(actual_mode, 0o644)
        # A later recognized source change must retain the same setup mode.
        catalog = json.loads((project / 'config/update/managed-copies.json').read_text())
        (self.bundle / 'config/update/managed-copies.json').write_text(json.dumps(catalog))
        for entry in catalog['files'].values():
            destination = self.bundle / entry['source']
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(project / entry['source'], destination)
        source = self.bundle / catalog['files'][relative]['source']
        source.write_text(source.read_text() + '# candidate revision fixture\n')
        copies = Copies(self.bundle, self.root, owner=os.getuid())
        updated = copies.apply(self.backup)
        item = next(item for item in updated['paths'] if item['path'] == str(target))
        self.assertEqual(item['state'], 'updated', item)
        self.assertEqual(target.stat().st_mode & 0o777, actual_mode)

    def test_absent_optional_copy_stays_absent(self):
        self.target.unlink()
        result = self.copies.apply(self.backup)
        self.assertEqual(result['paths'][0]['state'], 'absent')
        self.assertFalse(self.target.exists())
        self.assertFalse(self.backup.exists())


if __name__ == '__main__':
    unittest.main()
