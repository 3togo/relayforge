"""Opt-in postinst integration tests against an isolated set of user units."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SYSTEMCTL = '/usr/bin/systemctl'
SYSTEMD_RUN = '/usr/bin/systemd-run'
UNIT_MAP = {
    'relayforge-native.service': 'relayforge-postinst-native-test.service',
    'relayforge-create-ap.service': 'relayforge-postinst-create-ap-test.service',
}


@unittest.skipUnless(os.environ.get('RELAYFORGE_SYSTEMD_INTEGRATION') == '1',
                     'set RELAYFORGE_SYSTEMD_INTEGRATION=1 to exercise user systemd')
class PostinstSystemdTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(
            prefix='relayforge-systemd-', dir=Path.home() / 'temp')
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        self.bin = self.work / 'bin'
        self.bin.mkdir()
        self.log = self.work / 'commands.jsonl'
        for unit in UNIT_MAP.values():
            state = self.run_systemctl('show', unit, '--property=LoadState',
                                       '--property=ActiveState', check=False)
            self.assertIn('LoadState=not-found', state,
                          f'refusing to replace existing user unit {unit}')
            self.addCleanup(self.run_systemctl, 'stop', unit, check=False)
            self.addCleanup(self.run_systemctl, 'reset-failed', unit, check=False)
        self.write_wrapper('systemctl')
        self.write_wrapper('deb-systemd-invoke')
        for name in ('deb-systemd-helper', 'aa-complain', 'apparmor_parser'):
            path = self.bin / name
            path.write_text('#!/bin/sh\nexit 0\n')
            path.chmod(0o755)

    def run_systemctl(self, *arguments, check=True):
        return subprocess.run(
            [SYSTEMCTL, '--user', *arguments], text=True, capture_output=True,
            check=check, timeout=10).stdout

    def write_wrapper(self, name):
        path = self.bin / name
        path.write_text(
            '#!/usr/bin/python3\n'
            'import json, os, subprocess, sys\n'
            f'unit_map = {UNIT_MAP!r}\n'
            'args = [unit_map.get(arg, arg) for arg in sys.argv[1:]]\n'
            'with open(os.environ["HOOK_LOG"], "a") as log:\n'
            '    log.write(json.dumps([os.path.basename(sys.argv[0]), *args]) + "\\n")\n'
            f'command = [{SYSTEMCTL!r}, "--user"]\n'
            'if os.path.basename(sys.argv[0]) == "systemctl":\n'
            '    args = [arg for arg in args if arg != "--system"]\n'
            'raise SystemExit(subprocess.call(command + args))\n')
        path.chmod(0o755)

    def start_unit(self, source, command=('/bin/sleep', '120')):
        subprocess.run(
            [SYSTEMD_RUN, '--user', '--quiet', '--collect',
             f'--unit={UNIT_MAP[source]}', '--property=Type=exec', *command],
            check=True, capture_output=True, text=True, timeout=10)

    def unit_state(self, source, prop):
        return self.run_systemctl('show', UNIT_MAP[source], f'--property={prop}',
                                  '--value').strip()

    def run_postinst(self):
        result = subprocess.run(
            ['/bin/sh', str(ROOT / 'packaging' / 'postinst'), 'configure'],
            env=dict(os.environ, PATH=f'{self.bin}:/usr/bin:/bin', HOOK_LOG=str(self.log)),
            capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_configure_reloads_and_restarts_every_running_unit(self):
        for source in UNIT_MAP:
            self.start_unit(source)
        before = {source: self.unit_state(source, 'InvocationID') for source in UNIT_MAP}
        self.run_postinst()
        for source in UNIT_MAP:
            self.assertEqual(self.unit_state(source, 'ActiveState'), 'active')
            self.assertNotEqual(self.unit_state(source, 'InvocationID'), before[source])
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        reload_index = next(index for index, call in enumerate(calls)
                            if 'daemon-reload' in call)
        restart_indices = [index for index, call in enumerate(calls)
                           if call[:3] == ['systemctl', '--system', 'try-restart']]
        self.assertEqual(len(restart_indices), 1)
        self.assertTrue(all(reload_index < index for index in restart_indices))
