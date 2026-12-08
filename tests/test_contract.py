"""Cross-language checks for the frozen RelayForge D-Bus contract."""
import ast
import json
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((ROOT / 'crates/relayforge-core/dbus-contract.json').read_text())


def literal_assignments(path):
    tree = ast.parse(path.read_text())
    values = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        try:
            value = ast.literal_eval(node.value)
        except (ValueError, TypeError):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                values[target.id] = value
    return values


def expected_signatures():
    result = {}
    for method in CONTRACT['methods']:
        args = [('in', signature) for signature in method['input']]
        args.extend(('out', signature) for signature in method['output'])
        result[('method', method['name'])] = tuple(args)
    for signal in CONTRACT['signals']:
        result[('signal', signal['name'])] = tuple(
            (arg['direction'], arg['type']) for arg in signal['args'])
    return result


def xml_signatures(xml):
    interface = ET.fromstring(xml).find(f"interface[@name='{CONTRACT['interface_name']}']")
    if interface is None:
        raise AssertionError('Contract interface missing from introspection XML')
    return {
        (child.tag, child.attrib['name']): tuple(
            (arg.attrib.get('direction', 'out' if child.tag == 'signal' else 'in'), arg.attrib['type'])
            for arg in child.findall('arg'))
        for child in interface if child.tag in {'method', 'signal'}
    }


class ContractTests(unittest.TestCase):
    def test_contract_has_unique_complete_identity_and_members(self):
        self.assertEqual(CONTRACT['schema_version'], 1)
        self.assertEqual(CONTRACT['bus_name'], 'io.github.erhanzeyrek.WifiHotspot')
        self.assertEqual(CONTRACT['object_path'], '/io/github/erhanzeyrek/WifiHotspot')
        self.assertEqual(CONTRACT['interface_name'], CONTRACT['bus_name'])
        self.assertEqual(len(CONTRACT['methods']), 10)
        self.assertEqual(len(CONTRACT['signals']), 3)
        self.assertEqual(len({method['name'] for method in CONTRACT['methods']}), 10)
        self.assertEqual(len({signal['name'] for signal in CONTRACT['signals']}), 3)
        for method in CONTRACT['methods']:
            self.assertRegex(method['input'], r'^[sb]*$')
            self.assertRegex(method['output'], r'^[sb]$')
            self.assertIn(method['reply'], {'boolean', 'status', 'clients', 'string_map',
                                            'interfaces', 'capabilities', 'operation'})

    def test_python_clients_share_the_canonical_identity(self):
        expected = {'BUS_NAME': CONTRACT['bus_name'], 'OBJECT_PATH': CONTRACT['object_path']}
        for relative in ('vendor/wifi-relay/settings/service_client.py',
                         'desktop/upstream_main.py', 'desktop/tray.py'):
            with self.subTest(path=relative):
                values = literal_assignments(ROOT / relative)
                for name, value in expected.items():
                    self.assertEqual(values[name], value)
        values = literal_assignments(ROOT / 'desktop/upstream_main.py')
        self.assertEqual(values['INTERFACE_NAME'], CONTRACT['interface_name'])
        values = literal_assignments(ROOT / 'desktop/adapter_setup.py')
        self.assertEqual(values['SERVICE'], CONTRACT['bus_name'])
        self.assertEqual(values['SERVICE_PATH'], CONTRACT['object_path'])

    def test_pinned_daemon_introspection_matches_contract(self):
        path = ROOT / 'vendor/wifi-relay/daemon/wifi-hotspot-daemon.py'
        tree = ast.parse(path.read_text())
        assignment = next(node for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == 'INTROSPECTION_XML'
                                  for target in node.targets))
        xml = eval(compile(ast.Expression(assignment.value), '<pinned XML>', 'eval'),
                   {'INTERFACE_NAME': CONTRACT['interface_name']})
        self.assertEqual(xml_signatures(xml), expected_signatures())

    def test_gnome_extension_introspection_matches_contract(self):
        source = (ROOT / 'desktop/extension.js').read_text()
        match = re.search(r'const HotspotDBusInterface = `([\s\S]*?)`;', source)
        self.assertIsNotNone(match)
        xml = match.group(1).replace('${INTERFACE_NAME}', CONTRACT['interface_name'])
        self.assertEqual(xml_signatures(xml), expected_signatures())
        self.assertIn(f"const BUS_NAME = '{CONTRACT['bus_name']}';", source)
        self.assertIn(f"const OBJECT_PATH = '{CONTRACT['object_path']}';", source)
        self.assertIn(f"const INTERFACE_NAME = '{CONTRACT['interface_name']}';", source)

    def test_c_applet_uses_the_canonical_identity(self):
        source = (ROOT / 'integration/nm-applet/wifi-relay.c').read_text()
        name = re.search(r'^#define RELAY_NAME "([^"]+)"$', source, re.MULTILINE)
        path = re.search(r'^#define RELAY_PATH "([^"]+)"$', source, re.MULTILINE)
        self.assertIsNotNone(name)
        self.assertIsNotNone(path)
        self.assertEqual(name.group(1), CONTRACT['bus_name'])
        self.assertEqual(path.group(1), CONTRACT['object_path'])

    def test_polkit_policy_matches_method_actions(self):
        expected = {method['action'] for method in CONTRACT['methods'] if method['action']}
        policy = ET.parse(ROOT / 'packaging/io.github.erhanzeyrek.WifiHotspot.policy').getroot()
        actions = {action.attrib['id']: action for action in policy.findall('action')}
        self.assertEqual(set(actions), expected)
        self.assertEqual(actions[CONTRACT['bus_name'] + '.control'].findtext('defaults/allow_active'), 'yes')
        self.assertEqual(actions[CONTRACT['bus_name'] + '.manage'].findtext('defaults/allow_active'), 'auth_admin_keep')

    def test_service_activation_files_use_the_canonical_bus_name(self):
        for relative in ('packaging/io.github.erhanzeyrek.WifiHotspot.service',
                         'packaging/create-ap-dbus.service'):
            with self.subTest(path=relative):
                values = dict(line.split('=', 1) for line in (ROOT / relative).read_text().splitlines()
                              if '=' in line)
                self.assertEqual(values['Name'], CONTRACT['bus_name'])


if __name__ == '__main__':
    unittest.main()
