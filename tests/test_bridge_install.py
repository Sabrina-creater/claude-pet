"""Exercise installer output with original fixtures, never installed vendor files."""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge_install import ADAPTERS, install, uninstall


# Keep these anchors independent of ADAPTERS: a wrong production binding must fail.
HOST_FIXTURES = {
    '2.1.263': '''
const state = {errors: []};
const $ = {subscriptions: [], bridgeCalls: []};
const J = {error(message) { state.errors.push(message); }};
const G = {kind: 'original-controller'};
let c4$;
c4$=G,$.subscriptions.push(G),state.activated=true;
module.exports = {state, context: $, controller: G};
''',
    '2.1.270': '''
const state = {errors: []};
const $ = {subscriptions: [], bridgeCalls: []};
const Q = {error(message) { state.errors.push(message); }};
const U = {kind: 'original-controller'};
let i6$;
i6$=U,$.subscriptions.push(U),state.activated=true;
module.exports = {state, context: $, controller: U};
''',
}
PAGE_PREFIX = '''
class Connection {
    constructor() { this.responses = []; }
    send(message) { this.responses.push(message); }
    async processRequestInner($,J){switch($.request.type){
        default: this.send({type: 'unhandled'});
    }}
}
class Sessions {
    constructor(context, settings) {
        this.context = context;
        this.settings = settings;
    }
}
const G = new Connection(), z = {kind: 'context'}, U = {kind: 'settings'};
let q;
'''
PAGE_FIXTURES = {
    '2.1.263': PAGE_PREFIX + '''
const T11 = Sessions;
q=new T11(z,U);
module.exports = {connection: G, sessions: q};
''',
    '2.1.270': PAGE_PREFIX + '''
const i51 = Sessions;
q=new i51(z,U);
module.exports = {connection: G, sessions: q};
''',
}
HOST_BRIDGE = '''
exports.install = (context, controller) => {
    if (global.petTestThrow) throw Error('fixture failure');
    context.bridgeCalls.push({context, controller});
};
'''
PAGE_BRIDGE = '''
function installPetOriginPage(connection, sessions) {
    connection.boundSessions = sessions;
    connection.petOriginHandler = async request => ({
        status: request.type === 'pet_origin_probe' ? 'prepared' : 'submitted',
        operation: request.type
    });
}
if (typeof module !== 'undefined') module.exports = {installPetOriginPage};
'''
NODE_CHECK = '''
const assert = require('node:assert/strict');
const path = require('node:path');
const hostPath = path.join(process.argv[1], 'extension.js');
const host = require(hostPath);
assert.equal(host.state.activated, true);
assert.deepEqual(host.state.errors, []);
assert.equal(host.context.bridgeCalls.length, 1);
assert.strictEqual(host.context.bridgeCalls[0].context, host.context);
assert.strictEqual(host.context.bridgeCalls[0].controller, host.controller);
assert.strictEqual(host.context.subscriptions[0], host.controller);

// The error path exercises each version's logger binding too.
delete require.cache[require.resolve(hostPath)];
global.petTestThrow = true;
const failedHost = require(hostPath);
assert.equal(failedHost.state.activated, true);
assert.deepEqual(failedHost.state.errors, ['Claude Pet bridge: fixture failure']);

async function checkPage() {
    const {connection, sessions} = require(path.join(process.argv[1], 'webview/index.js'));
    assert.strictEqual(connection.boundSessions, sessions);
    await connection.processRequestInner({requestId: 'probe-1', request: {type: 'pet_origin_probe'}});
    await connection.processRequestInner({requestId: 'send-1', request: {type: 'pet_origin_send'}});
    assert.deepEqual(connection.responses, [
        {type: 'response', requestId: 'probe-1', response: {status: 'prepared', operation: 'pet_origin_probe'}},
        {type: 'response', requestId: 'send-1', response: {status: 'submitted', operation: 'pet_origin_send'}}
    ]);
    delete connection.petOriginHandler;
    await connection.processRequestInner({requestId: 'missing-1', request: {type: 'pet_origin_probe'}});
    assert.equal(connection.responses[2].requestId, 'missing-1');
    assert.equal(connection.responses[2].response.status, 'retry');
}
checkPage().then(() => console.log('ok')).catch(error => {
    console.error(error);
    process.exitCode = 1;
});
'''


class BridgeInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='pet-installer-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.resources = self.root / 'resources'
        bridge = self.resources / 'bridge'
        bridge.mkdir(parents=True)
        (bridge / 'host.cjs').write_text(HOST_BRIDGE)
        (bridge / 'webview.js').write_text(PAGE_BRIDGE)
        adapters = {}
        for version in HOST_FIXTURES:
            adapters[version] = {**ADAPTERS[version], 'hashes': {
                'extension.js': hashlib.sha256(HOST_FIXTURES[version].encode()).hexdigest(),
                'webview/index.js': hashlib.sha256(PAGE_FIXTURES[version].encode()).hexdigest(),
            }}
        patched = patch.dict(ADAPTERS, adapters)
        patched.start()
        self.addCleanup(patched.stop)
        self.sequence = 0

    def extension(self, version):
        self.sequence += 1
        root = self.root / f'extension-{self.sequence}'
        (root / 'webview').mkdir(parents=True)
        (root / 'package.json').write_text(json.dumps(dict(publisher='Anthropic', version=version)))
        (root / 'extension.js').write_text(HOST_FIXTURES[version])
        (root / 'webview/index.js').write_text(PAGE_FIXTURES[version])
        return root

    def snapshot(self, root, timestamps=False):
        return {str(p.relative_to(root)): (
            p.read_bytes(), p.stat().st_mtime_ns if timestamps else None
        ) if p.is_file() else None for p in root.rglob('*')}

    def assert_refused_without_changes(self, root, operation):
        before = self.snapshot(root, timestamps=True)
        with self.assertRaises(ValueError):
            operation()
        self.assertEqual(self.snapshot(root, timestamps=True), before)

    @unittest.skipUnless(shutil.which('node'), 'Node is needed to execute the installed fixture')
    def test_both_versions_bind_original_objects_and_dispatch_responses(self):
        for version in HOST_FIXTURES:
            with self.subTest(version=version):
                root = self.extension(version)
                install(root, self.resources)
                result = subprocess.run([shutil.which('node'), '-e', NODE_CHECK, str(root)],
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(result.stdout.strip(), 'ok')

    def test_reinstall_is_idempotent_and_uninstall_restores_exact_bytes(self):
        for version in HOST_FIXTURES:
            with self.subTest(version=version):
                root = self.extension(version)
                originals = {name: (root / name).read_bytes()
                             for name in ('package.json', 'extension.js', 'webview/index.js')}
                install(root, self.resources)
                installed = self.snapshot(root)
                install(root, self.resources)
                self.assertEqual(self.snapshot(root), installed)
                uninstall(root)
                for name, content in originals.items():
                    self.assertEqual((root / name).read_bytes(), content)
                self.assertFalse((root / '.claude-pet-bridge.json').exists())
                self.assertFalse((root / 'claude-pet-origin.cjs').exists())

    def test_unknown_version_is_refused_without_changes(self):
        root = self.extension('2.1.270')
        (root / 'package.json').write_text(json.dumps(dict(publisher='Anthropic', version='999.0.0')))
        self.assert_refused_without_changes(root, lambda: install(root, self.resources))

    def test_modified_vendor_files_are_refused_before_installation(self):
        for version in HOST_FIXTURES:
            for name in ('extension.js', 'webview/index.js'):
                with self.subTest(version=version, file=name):
                    root = self.extension(version)
                    with (root / name).open('a') as file:
                        file.write('\n// an independent modification\n')
                    self.assert_refused_without_changes(root, lambda: install(root, self.resources))

    def test_modified_installed_files_or_backups_are_never_overwritten(self):
        for version in HOST_FIXTURES:
            for prefix in ('', '.claude-pet-original/'):
                for name in ('extension.js', 'webview/index.js'):
                    with self.subTest(version=version, file=prefix + name):
                        root = self.extension(version)
                        install(root, self.resources)
                        with (root / (prefix + name)).open('a') as file:
                            file.write('\n// preserve this change\n')
                        self.assert_refused_without_changes(root, lambda: install(root, self.resources))
                        self.assert_refused_without_changes(root, lambda: uninstall(root))

    def test_manifest_from_another_supported_version_is_refused(self):
        for version, other in (('2.1.263', '2.1.270'), ('2.1.270', '2.1.263')):
            with self.subTest(version=version):
                root = self.extension(version)
                install(root, self.resources)
                path = root / '.claude-pet-bridge.json'
                manifest = json.loads(path.read_text())
                manifest['version'] = other
                path.write_text(json.dumps(manifest))
                self.assert_refused_without_changes(root, lambda: install(root, self.resources))
                self.assert_refused_without_changes(root, lambda: uninstall(root))


if __name__ == '__main__':
    unittest.main()
