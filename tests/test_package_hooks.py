"""Exercise service lifecycle hooks with command doubles, never host services."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
UNITS = ('relayforge-native.service', 'relayforge-create-ap.service')


class PackageHookTests(unittest.TestCase):
    def hook_calls(self, hook, *arguments, active=(), fragments=None,
                   load_states=None, stop_fails=False, reload_fails=False,
                   try_restart_fails=False):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            log = work / 'commands.jsonl'
            state = work / 'state.json'
            state.write_text(json.dumps({
                'active': list(active),
                'fragments': fragments or {},
                'load_states': load_states or {},
                'stop_fails': stop_fails,
                'reload_fails': reload_fails,
                'try_restart_fails': try_restart_fails,
            }))
            command = work / 'command'
            command.write_text(
                '#!/usr/bin/python3\n'
                'import json, os, sys\n'
                'from pathlib import Path\n'
                'args = sys.argv[1:]\n'
                'name = Path(sys.argv[0]).name\n'
                'with open(os.environ["HOOK_LOG"], "a") as log:\n'
                '    log.write(json.dumps([name, *args]) + "\\n")\n'
                'path = Path(os.environ["HOOK_STATE"])\n'
                'state = json.loads(path.read_text())\n'
                'def save():\n'
                '    path.write_text(json.dumps(state))\n'
                'if name == "systemctl":\n'
                '    if "is-active" in args:\n'
                '        raise SystemExit(0 if args[-1] in state["active"] else 1)\n'
                '    if "show" in args:\n'
                '        prop = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--property="))\n'
                '        key = "fragments" if prop == "FragmentPath" else "load_states"\n'
                '        print(state[key].get(args[-1], ""))\n'
                '        raise SystemExit(0)\n'
                '    if "stop" in args:\n'
                '        if state["stop_fails"]:\n'
                '            raise SystemExit(1)\n'
                '        state["active"] = [unit for unit in state["active"] if unit != args[-1]]\n'
                '        save()\n'
                '    if "daemon-reload" in args:\n'
                '        raise SystemExit(1 if state["reload_fails"] else 0)\n'
                '    if "try-restart" in args:\n'
                '        if state["try_restart_fails"]:\n'
                '            raise SystemExit(1)\n'
                'elif name == "deb-systemd-invoke":\n'
                '    if args[0] == "stop":\n'
                '        if state["stop_fails"]:\n'
                '            raise SystemExit(1)\n'
                '        state["active"] = [unit for unit in state["active"] if unit not in args[1:]]\n'
                '        save()\n'
                'raise SystemExit(0)\n')
            command.chmod(0o755)
            for name in ('systemctl', 'deb-systemd-helper', 'deb-systemd-invoke',
                         'aa-complain', 'apparmor_parser'):
                (work / name).symlink_to(command)
            subprocess.run(['/bin/sh', str(ROOT / 'packaging' / hook), *arguments],
                           env=dict(os.environ, PATH=str(work), HOOK_LOG=str(log),
                                    HOOK_STATE=str(state)),
                           check=True, timeout=5)
            return [[Path(args[0]).name, *args[1:]]
                    for args in map(json.loads, log.read_text().splitlines())]

    def test_install_and_upgrade_preserve_disabled_services(self):
        for arguments in (('configure', ''), ('configure', '0.1.1'),
                          ('abort-upgrade', '0.1.1')):
            with self.subTest(arguments=arguments):
                calls = self.hook_calls('postinst', *arguments)
                for call in calls:
                    self.assertFalse(set(call[1:]) & {'enable', 'start', 'restart',
                                                       'try-restart', 'reset-failed'}, call)

    def test_configure_stops_active_unit_removed_by_backend_replacement(self):
        cases = (
            ({'relayforge-create-ap.service': '/dev/null/relayforge-create-ap.service'},
             {'relayforge-create-ap.service': 'loaded'}),
            ({}, {'relayforge-create-ap.service': 'not-found'}),
        )
        for arguments in (('configure', ''), ('configure', '0.1.1')):
            for fragments, load_states in cases:
                with self.subTest(arguments=arguments, fragments=fragments, load_states=load_states):
                    calls = self.hook_calls(
                        'postinst', *arguments,
                        active={'relayforge-create-ap.service'},
                        fragments=fragments, load_states=load_states)
                    stopped = {arg for call in calls if call[0] == 'deb-systemd-invoke'
                               and call[1] == 'stop' for arg in call[2:]}
                    restarted = {arg for call in calls if call[0] == 'systemctl'
                                 and 'try-restart' in call for arg in call[3:]}
                    started = {call[-1] for call in calls
                               if call[0] == 'systemctl' and 'start' in call}
                    self.assertEqual(stopped, {'relayforge-create-ap.service'})
                    self.assertEqual(restarted, set())
                    self.assertEqual(started, set())

    def test_configure_restarts_every_active_loaded_unit_without_version(self):
        calls = self.hook_calls(
            'postinst', 'configure',
            active=set(UNITS),
            fragments={unit: '/bin/sh' for unit in UNITS},
            load_states={unit: 'loaded' for unit in UNITS})
        restarted = {arg for call in calls if call[0] == 'systemctl'
                     and 'try-restart' in call for arg in call[3:]}
        self.assertEqual(restarted, set(UNITS))
        reload_index = calls.index(['systemctl', '--system', 'daemon-reload'])
        restart_indices = [index for index, call in enumerate(calls)
                           if call[0] == 'systemctl' and 'try-restart' in call]
        self.assertTrue(all(reload_index < index for index in restart_indices))

    def test_failed_unit_is_left_to_its_own_policy(self):
        calls = self.hook_calls(
            'postinst', 'configure',
            fragments={'relayforge-native.service': '/bin/sh'},
            load_states={'relayforge-native.service': 'loaded'})
        self.assertFalse(any(set(call[1:]) & {'reset-failed', 'start', 'try-restart',
                                              'restart'}
                             for call in calls))

    def test_abort_upgrade_reloads_without_restarting_running_services(self):
        calls = self.hook_calls(
            'postinst', 'abort-upgrade', '0.1.1',
            active={'relayforge-native.service'},
            fragments={'relayforge-native.service': '/bin/sh'},
            load_states={'relayforge-native.service': 'loaded'})
        self.assertIn(['systemctl', '--system', 'daemon-reload'], calls)
        self.assertFalse(any(call[0] == 'systemctl'
                             and set(call) & {'restart', 'try-restart', 'start'}
                             for call in calls))

    def test_configure_warns_but_succeeds_if_systemd_reload_fails(self):
        calls = self.hook_calls(
            'postinst', 'configure',
            active={'relayforge-native.service'},
            fragments={'relayforge-native.service': '/bin/sh'},
            load_states={'relayforge-native.service': 'loaded'},
            reload_fails=True)
        self.assertIn(['systemctl', '--system', 'daemon-reload'], calls)
        self.assertIn(['systemctl', '--system', 'try-restart',
                       'relayforge-native.service'], calls)

    def test_configure_warns_but_succeeds_if_try_restart_fails(self):
        calls = self.hook_calls(
            'postinst', 'configure',
            active={'relayforge-native.service'},
            fragments={'relayforge-native.service': '/bin/sh'},
            load_states={'relayforge-native.service': 'loaded'},
            try_restart_fails=True)
        self.assertIn(['systemctl', '--system', 'try-restart',
                       'relayforge-native.service'], calls)

    def test_configure_warns_but_succeeds_if_obsolete_unit_cannot_be_stopped(self):
        calls = self.hook_calls(
            'postinst', 'configure', '0.1.1',
            active={'relayforge-create-ap.service'},
            fragments={'relayforge-create-ap.service': '/dev/null/relayforge-create-ap.service'},
            load_states={'relayforge-create-ap.service': 'not-found'},
            stop_fails=True)
        self.assertIn(['deb-systemd-invoke', 'stop', 'relayforge-create-ap.service'], calls)
        self.assertIn(['systemctl', '--system', 'daemon-reload'], calls)
        self.assertFalse(any(call[0] == 'systemctl' and 'try-restart' in call
                             for call in calls))

    def test_removal_stops_both_backends(self):
        calls = self.hook_calls('prerm', 'remove')
        stopped = {arg for call in calls if call[0] == 'deb-systemd-invoke'
                   and call[1] == 'stop' for arg in call[2:]}
        self.assertEqual(stopped, set(UNITS))

    def test_purge_forgets_both_backends(self):
        calls = self.hook_calls('postrm', 'purge')
        purged = {arg for call in calls if call[:2] == ['deb-systemd-helper', 'purge']
                  for arg in call[2:]}
        self.assertEqual(purged, set(UNITS))
