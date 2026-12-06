"""Offline checks. All generated fixtures stay under ignored ops/private/tests/."""
from pathlib import Path
import importlib.util
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ops'))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


initializer = load_module('init_local', ROOT / 'ops/init-local.py')
rotator = load_module('rotate_key', ROOT / 'ops/rotate-client-key.py')
scanner = load_module('secret_scanner', ROOT / 'tools/check-secrets.py')


class CredentialTests(unittest.TestCase):
    def setUp(self):
        artifacts = ROOT / 'ops/private/tests'
        artifacts.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix='credentials-', dir=artifacts))
        self.host = 'fixture-device.fixture-tailnet.ts.net'
        initializer.initialize(self.root, self.host)
        self.file = self.root / 'ops/private/gateway-secrets.json'

    def read_keys(self):
        return json.loads(self.file.read_text())

    def test_reinitialization_preserves_all_keys(self):
        before = self.read_keys()
        initializer.initialize(self.root, self.host)
        self.assertTrue(before == self.read_keys())
        self.assertEqual(len(set(before.values())), 4)
        auth = (self.root / 'ops/private/client-auth.caddy').read_text()
        self.assertNotIn(before['CLOUD_API_KEY'], auth)
        self.assertIn('default denied', auth)

    def test_rotation_changes_only_selected_client(self):
        before = self.read_keys()
        backup = rotator.rotate(self.root, 2)
        after = self.read_keys()
        for field in before:
            self.assertEqual(before[field] == after[field], field != 'CLIENT_API_KEY_2')
        self.assertTrue(json.loads((backup / self.file.name).read_text()) == before)
        access = (self.root / 'ops/private/client-2-access.txt').read_text()
        auth = (self.root / 'ops/private/client-auth.caddy').read_text()
        self.assertIn(after['CLIENT_API_KEY_2'], access)
        self.assertNotIn(before['CLIENT_API_KEY_2'], auth)

    def test_duplicate_key_rejected_without_rewriting_config(self):
        data = self.read_keys()
        data['CLIENT_API_KEY_2'] = data['CLIENT_API_KEY']
        self.file.write_text(json.dumps(data))
        before = self.file.read_bytes()
        with self.assertRaises(ValueError):
            initializer.initialize(self.root, self.host)
        self.assertEqual(before, self.file.read_bytes())

    def test_host_change_rejected_without_rewriting_keys(self):
        before = self.file.read_bytes()
        with self.assertRaises(ValueError):
            initializer.initialize(self.root, 'another-device.fixture-tailnet.ts.net')
        self.assertEqual(before, self.file.read_bytes())

    def test_old_namespace_rejected_without_rewriting_keys(self):
        data = self.read_keys()
        data['LEGACY_API_KEY'] = data.pop('CLIENT_API_KEY')
        self.file.write_text(json.dumps(data))
        before = self.file.read_bytes()
        with self.assertRaises(ValueError):
            initializer.initialize(self.root, self.host)
        self.assertEqual(before, self.file.read_bytes())

    def test_scanner_detects_tokens_without_echoing_them(self):
        dummy = ('sk-client-' + 'ab' * 32).encode()
        results = scanner.scan_blob('example.txt', dummy)
        self.assertTrue(any(row['rule'] == 'api-token' for row in results))
        self.assertNotIn(dummy.decode(), json.dumps(results))
        self.assertTrue(scanner.forbidden_path('ops/private/anything.json'))
        self.assertFalse(scanner.forbidden_path('ssh.txt.example'))


if __name__ == '__main__':
    unittest.main()
