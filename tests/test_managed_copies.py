"""Protect installed executable copies against customization and unsafe paths."""
import json
import os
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

    def test_absent_optional_copy_stays_absent(self):
        self.target.unlink()
        result = self.copies.apply(self.backup)
        self.assertEqual(result['paths'][0]['state'], 'absent')
        self.assertFalse(self.target.exists())
        self.assertFalse(self.backup.exists())


if __name__ == '__main__':
    unittest.main()
