"""Consent-driven Wi-Fi role setup through NetworkManager, with timed rollback.

Discovery never reads secrets or changes networking. Only apply(), after the
confirmation button, may copy credentials or change connections.
"""
from dataclasses import dataclass
from pathlib import Path
import time
import uuid
import os
import json
import subprocess

from gi.repository import Gio, GLib
from adapter_limits import AP_CAPABILITY

NM = 'org.freedesktop.NetworkManager'
ROOT = '/org/freedesktop/NetworkManager'
DEVICE = NM + '.Device'
WIRELESS = DEVICE + '.Wireless'
ACTIVE = NM + '.Connection.Active'
PROFILE = NM + '.Settings.Connection'
SERVICE = 'io.github.erhanzeyrek.WifiHotspot'
SERVICE_PATH = '/io/github/erhanzeyrek/WifiHotspot'
ROLE_KEYS = ('WIFI_IFACE', 'INTERNET_IFACE', 'NM_SEPARATE_RADIOS')


def role_values(config):
    return {key: config.get(key, '0' if key == 'NM_SEPARATE_RADIOS' else None) for key in ROLE_KEYS}


class SetupError(RuntimeError):
    pass


def unpack(value):
    while isinstance(value, GLib.Variant):
        value = value.unpack()
    return value


class Bus:
    def __init__(self, *, privileged=False):
        if privileged and os.geteuid() != 0:
            raise SetupError('The adapter setup helper requires administrator authorization.')
        self.privileged = privileged
        self.connection = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        # Pin discovery and mutation to the same NetworkManager process.
        self.owner = self.connection.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus',
            'org.freedesktop.DBus', 'GetNameOwner', GLib.Variant('(s)', (NM,)),
            None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]

    def call(self, path, interface, method, signature='()', values=(), *, interactive=False):
        destination = SERVICE if interface == SERVICE else self.owner
        try:
            result = self.connection.call_sync(destination, path, interface, method,
                GLib.Variant(signature, values), None,
                Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION if interactive and not self.privileged else Gio.DBusCallFlags.NONE,
                60000 if interactive else 5000, None)
            if method in ('GetSettings', 'GetSecrets'):
                return (settings_from_variant(result.get_child_value(0)),)
            return result.unpack()
        except GLib.Error as error:
            # Do not propagate NM diagnostics containing settings/credentials.
            raise SetupError(f'{method} could not be completed. Check authorization and Wi-Fi availability.') from error

    def properties(self, path, interface):
        return {key: unpack(value) for key, value in
                self.call(path, 'org.freedesktop.DBus.Properties', 'GetAll', '(s)', (interface,))[0].items()}

    def settings(self, path):
        return self.call(path, PROFILE, 'GetSettings')[0]

    def service(self, method, values=()):
        signature = '(s)' if values else '()'
        reply = self.call(SERVICE_PATH, SERVICE, method, signature, values, interactive=True)[0]
        return json.loads(reply) if isinstance(reply, str) else reply


def settings_from_variant(value):
    result = {}
    for index in range(value.n_children()):
        entry = value.get_child_value(index)
        section = entry.get_child_value(0).get_string()
        result[section] = {}
        fields = entry.get_child_value(1)
        for index in range(fields.n_children()):
            field = fields.get_child_value(index)
            result[section][field.get_child_value(0).get_string()] = field.get_child_value(1).get_variant()
    return result


def transferred_settings(original, interface):
    """Copy the saved network, removing only bindings to the original hardware/AP."""
    settings = {section: dict(fields) for section, fields in original.items()}
    connection = settings['connection']
    connection.update({'id': GLib.Variant('s', 'RelayForge Internet (' + interface + ')'),
                       'uuid': GLib.Variant('s', str(uuid.uuid4())),
                       'interface-name': GLib.Variant('s', interface),
                       'autoconnect': GLib.Variant('b', False)})
    for key in ('timestamp', 'stable-id', 'master', 'slave-type', 'controller', 'port-type'):
        connection.pop(key, None)
    match = settings.get('match', {})
    for key in ('interface-name', 'driver', 'path'):
        match.pop(key, None)
    wifi = settings['802-11-wireless']
    for key in ('band', 'channel', 'bssid', 'mac-address', 'cloned-mac-address', 'assigned-mac-address', 'seen-bssids'):
        wifi.pop(key, None)
    return settings


@dataclass(frozen=True)
class Plan:
    hotspot: str
    internet: str
    hotspot_device: str
    internet_device: str
    original_active: str
    profile: str
    ssid: bytes
    access_point: str
    hotspot_index: int
    internet_index: int
    move_internet: bool

    @property
    def explanation(self):
        network = self.ssid.decode('utf-8', errors='replace')
        action = ('RelayForge will reuse the saved Wi-Fi credentials without showing the password. '
                  'It will connect the Internet adapter first, then disconnect the current Wi-Fi adapter. '
                  'One administrator approval covers the switch. A missing Wi-Fi password may still be requested. '
                  'Internet may briefly pause. A hotel or captive portal may ask you to sign in again. '
                  if self.move_internet else 'Your current Internet connection will stay on its current adapter. ')
        return (f'Use {self.internet} for Internet on “{network}”, '
                f'and {self.hotspot} for the hotspot.\n\n' + action +
                'The hotspot will start after the adapter roles are ready. '
                'If setup fails, NetworkManager will restore the previous connections.')


def discover(bus, sys_net=Path('/sys/class/net')):
    devices = []
    for path in bus.call(ROOT, NM, 'GetDevices')[0]:
        props = bus.properties(path, DEVICE)
        if props.get('DeviceType') != 2 or not props.get('Managed'):
            continue
        name = props['Interface']
        link = sys_net / name
        try:
            phy = (link / 'phy80211').resolve(strict=True)
            index = int((link / 'ifindex').read_text())
        except (OSError, ValueError):
            continue
        caps = bus.properties(path, WIRELESS).get('WirelessCapabilities', 0)
        devices.append((name, path, props, caps, phy, index))
    candidates = []
    primary = bus.properties(ROOT, NM).get('PrimaryConnection')
    for source in devices:
        if source[2].get('State') != 100:
            continue
        active = bus.properties(source[2]['ActiveConnection'], ACTIVE)
        if active.get('Type') != '802-11-wireless' or not (active.get('Default') or source[2]['ActiveConnection'] == primary):
            continue
        profile = active['Connection']
        settings = bus.settings(profile)
        wifi = settings.get('802-11-wireless', {})
        if unpack(wifi.get('mode', 'infrastructure')) != 'infrastructure':
            continue
        ssid = bytes(unpack(wifi.get('ssid', b'')))
        if not ssid:
            continue
        for idle in devices:
            if idle[2].get('State') != 30 or idle[4] == source[4]:
                continue
            if idle[3] & AP_CAPABILITY:
                # Prefer leaving Internet untouched whenever another radio can
                # provide AP mode. Bus type/vendor/interface spelling is irrelevant.
                hotspot, internet, transfer, point = idle, source, False, '/'
            elif source[3] & AP_CAPABILITY:
                hotspot, internet, transfer = source, idle, True
                points = []
                for path in bus.properties(internet[1], WIRELESS).get('AccessPoints', []):
                    ap = bus.properties(path, NM + '.AccessPoint')
                    if bytes(ap.get('Ssid', [])) == ssid and ap.get('Mode') == 2:
                        points.append((ap.get('Strength', 0), path))
                if not points:
                    continue
                point = max(points)[1]
            else:
                continue
            plan = Plan(hotspot[0], internet[0], hotspot[1], internet[1],
                        source[2]['ActiveConnection'], profile, ssid, point,
                        hotspot[5], internet[5], transfer)
            # Prefer the current default Internet connection, then no transfer,
            # with interface names used only as a deterministic final tie-break.
            candidates.append(((not active.get('Default', False), transfer, hotspot[0], internet[0]), plan))
    return min(candidates, key=lambda item: item[0])[1] if candidates else None


HELPER = '/usr/lib/relayforge/relayforge-adapter-setup'


def apply_authorized(plan):
    """Request one approval; the fixed helper owns every privileged step."""
    from dataclasses import asdict
    data = asdict(plan)
    data['ssid'] = list(plan.ssid)
    try:
        result = subprocess.run(['/usr/bin/pkexec', '--disable-internal-agent', HELPER,
                                 json.dumps(data)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except OSError as error:
        raise SetupError('The installed adapter setup helper could not be started.') from error
    if result.returncode == 126:
        raise SetupError('Administrator approval was cancelled. No adapter changes were made.')
    if result.returncode == 127:
        raise SetupError('Administrator approval was not granted. No adapter changes were made.')
    try:
        reply = json.loads(result.stdout)
    except (ValueError, TypeError) as error:
        raise SetupError('The adapter setup helper exited without a result. Check the connections before retrying.') from error
    if not isinstance(reply, dict) or not reply.get('success') or result.returncode:
        message = reply.get('error') if isinstance(reply, dict) else None
        raise SetupError(message or 'The adapter setup helper could not finish switching.')
    return reply


def privileged_main(arguments=None):
    """Only a fresh, rediscovered plan can reach the privileged transaction."""
    import sys
    arguments = sys.argv[1:] if arguments is None else arguments
    try:
        if os.geteuid() != 0:
            raise SetupError('Administrator authorization is required for adapter switching.')
        if len(arguments) != 1 or len(arguments[0]) > 8192:
            raise SetupError('Invalid adapter setup request.')
        data = json.loads(arguments[0])
        if not isinstance(data, dict):
            raise SetupError('Invalid adapter setup request.')
        ssid = data.get('ssid')
        if not isinstance(ssid, list) or not 1 <= len(ssid) <= 32 or not all(type(value) is int and 0 <= value <= 255 for value in ssid):
            raise SetupError('Invalid network identity in adapter setup request.')
        if type(data.get('move_internet')) is not bool:
            raise SetupError('Invalid adapter setup request.')
        data['ssid'] = bytes(ssid)
        plan = Plan(**data)
        result = apply(Bus(privileged=True), plan)
        print(json.dumps(result))
        return 0
    except SetupError as error:
        print(json.dumps({'success': False, 'error': str(error)}))
    except Exception:
        # Never print a traceback or credential-bearing transport diagnostics.
        print(json.dumps({'success': False, 'error': 'Adapter setup failed. Check the connections before retrying.'}))
    return 1


def apply(bus, plan, *, wait=time.sleep, now=time.monotonic, sys_net=Path('/sys/class/net')):
    """Run the existing bounded transaction inside the authorized helper."""
    # Re-discover to reject unplug, roam, new profiles and changed device paths.
    fresh = discover(bus, sys_net)
    if fresh != plan:
        raise SetupError('Wi-Fi devices or the current network changed. Review the setup again.')
    old = bus.service('GetConfig')
    status = bus.service('GetStatus')
    if old.get('BACKEND') != 'networkmanager' or status.get('active') or status.get('desired_active'):
        raise SetupError('Stop the hotspot and select the NetworkManager backend before setting up adapters.')
    if plan.move_internet:
        original = bus.settings(plan.profile)
        for family in ('ipv4', 'ipv6'):
            fields = original.get(family, {})
            if unpack(fields.get('method', 'auto')) == 'manual' or unpack(fields.get('address-data', [])) or unpack(fields.get('addresses', [])):
                raise SetupError('This network has manually assigned addresses. Connect the Internet adapter manually before setting up roles.')
        if unpack(original.get('ipv4', {}).get('method', 'auto')) != 'auto':
            raise SetupError('Automatic adapter transfer requires an IPv4 DHCP connection. Connect the Internet adapter manually first.')
    checkpoint = bus.call(ROOT, NM, 'CheckpointCreate', '(aouu)',
                          ([plan.hotspot_device, plan.internet_device], 120, 0), interactive=True)[0]
    saved = False
    attempted_start = False
    def renew():
        bus.call(ROOT, NM, 'CheckpointAdjustRollbackTimeout', '(ou)', (checkpoint, 120), interactive=True)
    def call(*args, **kwargs):
        renew()
        return bus.call(*args, **kwargs)
    def service(*args, **kwargs):
        renew()
        return bus.service(*args, **kwargs)
    try:
        if plan.move_internet:
            settings = transferred_settings(bus.settings(plan.profile), plan.internet)
            # Request secrets only after consent. Agent-owned credentials may still
            # require NetworkManager's normal password prompt during activation.
            for section in ('802-11-wireless-security', '802-1x'):
                if section not in settings:
                    continue
                try:
                    reply = call(plan.profile, PROFILE, 'GetSecrets', '(s)', (section,), interactive=True)[0]
                except SetupError:
                    continue
                for group, fields in reply.items():
                    for key, variant in fields.items():
                        settings.setdefault(group, {})[key] = variant
                        if key + '-flags' in settings[group]:
                            settings[group][key + '-flags'] = GLib.Variant('u', 0)
            # A volatile profile stays connected when this app closes, but is
            # removed on disconnection, including checkpoint rollback. Never
            # enable global deletion of unrelated new NetworkManager profiles.
            _, active, _ = call(ROOT, NM, 'AddAndActivateConnection2', '(a{sa{sv}}ooa{sv})',
                (settings, plan.internet_device, plan.access_point,
                 {'persist': GLib.Variant('s', 'volatile')}), interactive=True)
            deadline = now() + 45
            while True:
                props = bus.properties(active, ACTIVE)
                if props.get('State') == 2:
                    break
                if props.get('State', 0) >= 3 or now() >= deadline:
                    raise SetupError('The Internet adapter could not connect. The previous connection will be restored.')
                wait(0.2)
        renew()
        device = bus.properties(plan.internet_device, DEVICE)
        expected_active = active if plan.move_internet else plan.original_active
        if device.get('State') != 100 or device.get('ActiveConnection') != expected_active:
            raise SetupError('The Internet adapter connection changed during setup.')
        ip4 = bus.properties(device.get('Ip4Config', '/'), NM + '.IP4Config')
        if not ip4.get('Gateway'):
            raise SetupError('The Internet adapter has no Internet gateway. The previous connection will be restored.')
        if plan.move_internet:
            parent = bus.properties(plan.hotspot_device, DEVICE)
            if parent.get('ActiveConnection') != plan.original_active:
                raise SetupError('The original Wi-Fi connection changed. Review the adapter roles again.')
            # Explicit Disconnect prevents automatic reactivation of the original
            # network, without editing that saved profile.
            call(plan.hotspot_device, DEVICE, 'Disconnect', interactive=True)
        patch = {'WIFI_IFACE': plan.hotspot, 'INTERNET_IFACE': plan.internet,
                 'NM_SEPARATE_RADIOS': '1'}
        current = service('GetConfig')
        if role_values(current) != role_values(old):
            raise SetupError('Hotspot settings changed during setup. Please retry.')
        saved = True  # Include an ambiguous SetConfig reply in rollback.
        if not service('SetConfig', (json.dumps(patch),)):
            raise SetupError('The adapter roles could not be saved.')
        attempted_start = True
        result = service('Start')
        if not result.get('success'):
            raise SetupError(result.get('error') or 'The hotspot could not start.')
        call(ROOT, NM, 'CheckpointDestroy', '(o)', (checkpoint,), interactive=True)
        return result
    except Exception as error:
        failures = []
        if attempted_start:
            try:
                if not bus.service('Stop'):
                    failures.append('hotspot cleanup')
            except Exception:
                failures.append('hotspot cleanup')
        if saved:
            try:
                current = role_values(bus.service('GetConfig'))
                if current != role_values(old):
                    if current != role_values(patch) or not bus.service('SetConfig', (json.dumps(role_values(old)),)):
                        failures.append('settings restore (roles changed during setup)')
            except Exception:
                failures.append('settings restore')
        try:
            restored = bus.call(ROOT, NM, 'CheckpointRollback', '(o)', (checkpoint,), interactive=True)[0]
            if any(value != 0 for value in restored.values()):
                failures.append('connection restore')
        except Exception:
            failures.append('connection restore (checkpoint status is unconfirmed)')
        if failures:
            raise SetupError('Setup failed; recovery needs attention: ' + ', '.join(failures)) from error
        if isinstance(error, SetupError):
            raise
        raise SetupError('Adapter setup failed. The previous connections were restored.') from error


def background(operation, completed):
    """Keep D-Bus waits and connection polling off the GTK main thread."""
    import threading
    def run():
        try:
            result, error = operation(), None
        except Exception as failure:
            result, error = None, failure
        def deliver():
            completed(result, error)
            return GLib.SOURCE_REMOVE
        GLib.idle_add(deliver)
    threading.Thread(target=run, daemon=True).start()
