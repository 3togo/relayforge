"""Role selection and consent transaction, without system-bus or Wi-Fi changes."""
import json
import io
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
import sys
import tempfile
import unittest
from gi.repository import GLib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop'))
import adapter_setup as roles


class FakeBus:
    def __init__(self):
        self.events = []
        self.failure = None
        self.parent_connected = True
        self.config = dict(BACKEND='networkmanager', WIFI_IFACE='intel0', INTERNET_IFACE='intel0',
                           FREQ_BAND='auto', CHANNEL='default')
        self.old = dict(self.config)
        self.original = {
            'connection': {'id': GLib.Variant('s', 'Hotel'), 'uuid': GLib.Variant('s', 'old-uuid'),
                           'interface-name': GLib.Variant('s', 'intel0')},
            '802-11-wireless': {'ssid': GLib.Variant('ay', b'Hotel'), 'band': GLib.Variant('s', 'a'),
                               'bssid': GLib.Variant('s', 'aa:bb:cc:dd:ee:ff'),
                               'mac-address': GLib.Variant('ay', b'123456'),
                               'cloned-mac-address': GLib.Variant('s', '01:02:03:04:05:06')},
            '802-11-wireless-security': {'key-mgmt': GLib.Variant('s', 'wpa-psk'), 'psk-flags': GLib.Variant('u', 1)},
            'ipv4': {'method': GLib.Variant('s', 'auto')},
        }
        self.new_settings = None
        self.hotspot = False
        self.checkpoint = False
        self.usb_idle = True
        self.gateway = True
        self.ssid = b'Hotel'
        self.usb_ap = False

    def settings(self, path):
        return self.original

    def properties(self, path, interface):
        if path == roles.ROOT and interface == roles.NM:
            return {'PrimaryConnection': '/original'}
        if interface == roles.DEVICE:
            if path == '/intel':
                return dict(DeviceType=2, Managed=True, Interface='intel0', State=100 if self.parent_connected else 30,
                            ActiveConnection='/original' if self.parent_connected else '/', Ip4Config='/ip4')
            if path == '/usb':
                return dict(DeviceType=2, Managed=True, Interface='usb0', State=30 if self.usb_idle else 100,
                            ActiveConnection='/new', Ip4Config='/ip4')
        if interface == roles.WIRELESS:
            return dict(WirelessCapabilities=0x40 if path == '/intel' or self.usb_ap else 0,
                        AccessPoints=['/ap'])
        if interface == roles.ACTIVE:
            if path == '/original':
                return dict(Type='802-11-wireless', Connection='/profile', Default=True)
            self.events.append('usb-ready')
            return dict(State=4 if self.failure == 'activation' else 2)
        if interface == roles.NM + '.AccessPoint':
            return dict(Ssid=self.ssid, Mode=2, Strength=70)
        if interface == roles.NM + '.IP4Config':
            return dict(Gateway='192.0.2.1' if self.gateway else '')
        raise AssertionError((path, interface))

    def call(self, path, interface, method, signature='()', values=(), **kwargs):
        self.events.append(method)
        if self.failure == method:
            raise roles.SetupError('Simulated failure: ' + method)
        if method == 'GetDevices':
            return (['/intel', '/usb'],)
        if method == 'CheckpointCreate':
            self.checkpoint = True
            self.asserted_devices, self.timeout, self.flags = values
            return ('/checkpoint',)
        if method == 'GetSecrets':
            return ({'802-11-wireless-security': {'psk': GLib.Variant('s', 'private-do-not-display')}},)
        if method == 'AddAndActivateConnection2':
            self.new_settings = values[0]
            self.usb_idle = False
            return ('/new-profile', '/new', {})
        if method == 'Disconnect':
            self.parent_connected = False
        if method == 'CheckpointRollback':
            self.parent_connected = True
            self.usb_idle = True
            self.new_settings = None
            self.checkpoint = False
            return ({'/intel': 0, '/usb': 0},)
        if method == 'CheckpointDestroy':
            self.checkpoint = False
        return ()

    def service(self, method, values=()):
        self.events.append(method)
        if self.failure == method:
            raise roles.SetupError('Simulated failure: ' + method)
        if method == 'GetConfig':
            return dict(self.config)
        if method == 'GetStatus':
            return {'active': self.hotspot}
        if method == 'SetConfig':
            self.config.update(json.loads(values[0]))
            return True
        if method == 'Start':
            self.hotspot = True
            return {'success': True, 'status': {'active': True}}
        if method == 'Stop':
            self.hotspot = False
            return True
        raise AssertionError(method)


class AdapterSetupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.net = self.root / 'net'
        self.net.mkdir()
        for name, kind, index in (('intel0', 'pci', 3), ('usb0', 'usb', 4)):
            device = self.root / kind / name
            device.mkdir(parents=True)
            phy = self.root / ('phy' + str(index))
            phy.mkdir()
            (device / 'phy80211').symlink_to(phy)
            (device / 'ifindex').write_text(str(index))
            (self.net / name).symlink_to(device)
        self.bus = FakeBus()

    def plan(self):
        return roles.discover(self.bus, self.net)

    def apply(self):
        return roles.apply(self.bus, self.plan(), sys_net=self.net)

    def test_discovery_proposes_hardware_roles_without_secrets_or_mutations(self):
        plan = self.plan()
        self.assertEqual((plan.internet, plan.hotspot), ('usb0', 'intel0'))
        self.assertIn('saved Wi-Fi credentials', plan.explanation)
        self.assertIn('sign in again', plan.explanation)
        self.assertEqual(self.bus.events, ['GetDevices'])

    def test_only_visible_matching_network_on_independent_idle_radio_is_offered(self):
        for change in ('ssid', 'busy', 'same_phy'):
            with self.subTest(change=change):
                self.bus = FakeBus()
                if change == 'ssid':
                    self.bus.ssid = b'Other'
                elif change == 'busy':
                    self.bus.usb_idle = False
                else:
                    phy = self.root / 'usb/usb0/phy80211'
                    phy.unlink()
                    phy.symlink_to(self.root / 'phy3')
                self.assertIsNone(self.plan())
        self.assertNotIn('GetSecrets', self.bus.events)

    def test_spare_ap_capability_preserves_internet_without_copying_credentials(self):
        self.bus.usb_ap = True
        plan = self.plan()
        self.assertFalse(plan.move_internet)
        self.assertEqual((plan.internet, plan.hotspot), ('intel0', 'usb0'))
        self.assertTrue(self.apply()['success'])
        self.assertNotIn('GetSecrets', self.bus.events)
        self.assertNotIn('AddAndActivateConnection2', self.bus.events)
        self.assertNotIn('Disconnect', self.bus.events)

    def test_bus_type_and_hardware_model_do_not_influence_role_selection(self):
        other = self.root / 'pci/otherwifi'
        (self.root / 'usb/usb0').rename(other)
        (self.net / 'usb0').unlink()
        (self.net / 'usb0').symlink_to(other)
        self.assertEqual(self.plan().internet, 'usb0')

    def test_clone_keeps_security_and_ip_settings_and_removes_old_adapter_bindings(self):
        clone = roles.transferred_settings(self.bus.original, 'usb0')
        original = self.bus.original
        self.assertEqual(roles.unpack(clone['connection']['interface-name']), 'usb0')
        self.assertNotEqual(roles.unpack(clone['connection']['uuid']), 'old-uuid')
        self.assertEqual(roles.unpack(clone['802-11-wireless-security']['key-mgmt']), 'wpa-psk')
        self.assertEqual(clone['ipv4'], original['ipv4'])
        self.assertEqual(set(clone['802-11-wireless']), {'ssid'})
        self.assertEqual(roles.unpack(original['connection']['interface-name']), 'intel0')
        self.assertIn('band', original['802-11-wireless'])

    def test_success_transfers_secret_connects_usb_before_disconnect_and_starts_hotspot(self):
        self.assertTrue(self.apply()['success'])
        self.assertEqual((self.bus.config['WIFI_IFACE'], self.bus.config['INTERNET_IFACE']), ('intel0', 'usb0'))
        security = self.bus.new_settings['802-11-wireless-security']
        self.assertEqual(roles.unpack(security['psk']), 'private-do-not-display')
        self.assertEqual(roles.unpack(security['psk-flags']), 0)
        self.assertFalse(roles.unpack(self.bus.new_settings['connection']['autoconnect']))
        self.assertLess(self.bus.events.index('usb-ready'), self.bus.events.index('Disconnect'))
        self.assertLess(self.bus.events.index('CheckpointCreate'), self.bus.events.index('GetSecrets'))
        self.assertLess(self.bus.events.index('Start'), self.bus.events.index('CheckpointDestroy'))
        self.assertEqual((self.bus.timeout, self.bus.flags), (120, 0))
        self.assertFalse(self.bus.checkpoint)

    def test_failures_restore_connections_and_settings_and_clean_hotspot(self):
        for method in ('activation', 'Disconnect', 'Start', 'CheckpointDestroy'):
            with self.subTest(method=method):
                self.bus = FakeBus()
                self.bus.failure = method
                with self.assertRaises(roles.SetupError):
                    self.apply()
                self.assertTrue(self.bus.parent_connected)
                self.assertFalse(self.bus.hotspot)
                self.assertTrue(self.bus.usb_idle)
                self.assertEqual({key: self.bus.config[key] for key in self.bus.old}, self.bus.old)
                self.assertEqual(self.bus.config.get('NM_SEPARATE_RADIOS', '0'), '0')
                self.assertIsNone(self.bus.new_settings)

    def test_gateway_is_required_before_current_wifi_is_disconnected(self):
        self.bus.gateway = False
        with self.assertRaisesRegex(roles.SetupError, 'gateway'):
            self.apply()
        self.assertNotIn('Disconnect', self.bus.events)
        self.assertTrue(self.bus.parent_connected)

    def test_changed_device_identity_rejects_stale_confirmation(self):
        plan = self.plan()
        (self.root / 'usb/usb0/ifindex').write_text('99')
        with self.assertRaisesRegex(roles.SetupError, 'changed'):
            roles.apply(self.bus, plan, sys_net=self.net)
        self.assertNotIn('CheckpointCreate', self.bus.events)

    def test_hotspot_must_be_stopped_before_any_connection_mutation(self):
        self.bus.hotspot = True
        with self.assertRaisesRegex(roles.SetupError, 'Stop the hotspot'):
            self.apply()
        self.assertNotIn('CheckpointCreate', self.bus.events)

    def test_static_addresses_are_not_copied_onto_a_second_active_adapter(self):
        self.bus.original['ipv4']['method'] = GLib.Variant('s', 'manual')
        with self.assertRaisesRegex(roles.SetupError, 'manually assigned'):
            self.apply()
        self.assertNotIn('CheckpointCreate', self.bus.events)
        self.assertNotIn('GetSecrets', self.bus.events)

    def test_one_approval_round_trips_the_confirmed_plan_to_the_fixed_helper(self):
        plan = self.plan()
        reply = {'success': True, 'status': {'active': True}}
        with patch.object(roles.subprocess, 'run', return_value=SimpleNamespace(
                returncode=0, stdout=json.dumps(reply), stderr='')) as run:
            self.assertEqual(roles.apply_authorized(plan), reply)
        run.assert_called_once()
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ['/usr/bin/pkexec', '--disable-internal-agent', roles.HELPER])
        self.assertNotIn('private-do-not-display', command[-1])
        output = io.StringIO()
        with patch.object(roles.os, 'geteuid', return_value=0), \
             patch.object(roles, 'Bus', return_value=self.bus) as bus, \
             patch.object(roles, 'apply', return_value=reply) as transaction, redirect_stdout(output):
            self.assertEqual(roles.privileged_main([command[-1]]), 0)
        bus.assert_called_once_with(privileged=True)
        transaction.assert_called_once_with(self.bus, plan)
        self.assertEqual(json.loads(output.getvalue()), reply)

    def test_cancelled_approval_never_falls_back_to_the_unprivileged_transaction(self):
        with patch.object(roles.subprocess, 'run', return_value=SimpleNamespace(
                returncode=126, stdout='', stderr='cancelled')) as run, \
             patch.object(roles, 'apply') as transaction:
            with self.assertRaisesRegex(roles.SetupError, 'cancelled'):
                roles.apply_authorized(self.plan())
        run.assert_called_once()
        transaction.assert_not_called()
        self.assertNotIn('CheckpointCreate', self.bus.events)

    def test_helper_rejects_non_root_and_oversized_or_invalid_requests_before_bus_access(self):
        for uid, request in ((1000, '{}'), (0, 'x' * 8193), (0, '{"ssid": 999999999}')):
            with self.subTest(uid=uid, request_length=len(request)), \
                 patch.object(roles.os, 'geteuid', return_value=uid), \
                 patch.object(roles, 'Bus') as bus, redirect_stdout(io.StringIO()):
                self.assertEqual(roles.privileged_main([request]), 1)
                bus.assert_not_called()

    def test_privileged_bus_never_requests_another_interactive_authorization(self):
        connection = Mock()
        connection.call_sync.side_effect = [GLib.Variant('(s)', (':1.999',)), GLib.Variant('()', ())]
        with patch.object(roles.os, 'geteuid', return_value=0), \
             patch.object(roles.Gio, 'bus_get_sync', return_value=connection):
            bus = roles.Bus(privileged=True)
            bus.call(roles.ROOT, roles.NM, 'CheckpointCreate', '(aouu)', (['/device'], 120, 0), interactive=True)
        self.assertEqual(connection.call_sync.call_args.args[6], roles.Gio.DBusCallFlags.NONE)

    def test_variant_settings_preserve_arrays_and_unsigned_property_types(self):
        value = GLib.Variant('a{sa{sv}}', self.bus.original)
        decoded = roles.settings_from_variant(value)
        self.assertEqual(decoded, self.bus.original)
        self.assertEqual(decoded['802-11-wireless-security']['psk-flags'].get_type_string(), 'u')
