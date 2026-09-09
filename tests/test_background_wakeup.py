import json
import os
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from background_wakeup import BackgroundSender, WakeSender
from bridge_install import install

ID = '12345678-1234-4234-8234-123456789abc'
TEXT = 'Continue [Claude Pet wake:' + 'a' * 32 + ']'


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='pet-', dir='/tmp')
        self.addCleanup(self.temp.cleanup)
        self.sender = BackgroundSender(self.temp.name)
        self.sender.directory.mkdir(mode=0o700)
        self.target = dict(provider='claude', channel='vscode', id=ID)

    def endpoint(self, responder):
        path = self.sender.directory / 'test.sock'
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(path))
        path.chmod(0o600)
        server.listen(5)
        server.settimeout(0.1)
        stop = threading.Event()
        descriptor = self.sender.directory / 'test.json'
        descriptor.write_text(json.dumps(dict(protocol=1, pid=os.getpid(), token='test-secret', socket=str(path))))
        descriptor.chmod(0o600)
        self.requests = []

        def work():
            while not stop.is_set():
                try:
                    client, _ = server.accept()
                except socket.timeout:
                    continue
                with client:
                    data = b''
                    while b'\n' not in data:
                        data += client.recv(8192)
                    request = json.loads(data)
                    self.requests.append(request)
                    answer = responder(request)
                    if answer is not None:
                        client.sendall((json.dumps(answer)+'\n').encode())
        thread = threading.Thread(target=work, daemon=True)
        thread.start()

        def clean():
            stop.set()
            thread.join(timeout=2)
            server.close()
        self.addCleanup(clean)

    def response(self, request):
        if request['operation'] == 'probe':
            return dict(status='prepared', sessionId=ID, pageId='original', lastUserId='previous')
        return dict(status='submitted', sessionId=ID, pageId='original', pageReceived=True, backendReceived=True)

    def test_real_socket_same_session_and_authenticated_request(self):
        self.endpoint(self.response)
        answer = self.sender.send(self.target, TEXT, '', lambda:True)
        self.assertEqual(answer['status'], 'submitted')
        self.assertEqual([r['operation'] for r in self.requests], ['probe', 'send'])
        self.assertTrue(all(r['token']=='test-secret' and r['sessionId']==ID for r in self.requests))

    def test_locked_route_never_calls_gui_or_accessibility(self):
        self.endpoint(self.response)
        routed = WakeSender(self.temp.name, lambda _:self.fail('opened a GUI page'))
        with patch.object(routed.page, 'send', side_effect=AssertionError('GUI send')), \
             patch.object(routed.page, 'available', side_effect=AssertionError('AX permission check')):
            self.assertTrue(routed.available(self.target))
            self.assertEqual(routed.send(self.target, TEXT, '', lambda:True)['status'], 'submitted')

    def test_lost_send_reply_never_falls_back_or_retries(self):
        self.endpoint(lambda r:self.response(r) if r['operation']=='probe' else None)
        self.assertEqual(self.sender.send(self.target, TEXT, '', lambda:True)['status'], 'uncertain')
        self.assertEqual(len(self.requests), 2)

    def test_inconsistent_page_receipt_is_not_success(self):
        self.endpoint(lambda r:self.response(r) if r['operation']=='probe' else dict(status='submitted', sessionId=ID))
        self.assertEqual(self.sender.send(self.target, TEXT, '', lambda:True)['status'], 'uncertain')

    def test_paused_after_probe_does_not_submit(self):
        self.endpoint(self.response)
        self.assertEqual(self.sender.send(self.target, TEXT, '', lambda:len(self.requests)==0)['status'], 'cancelled')
        self.assertEqual(len(self.requests), 1)

    def test_world_readable_endpoint_is_ignored(self):
        self.endpoint(self.response)
        (self.sender.directory/'test.json').chmod(0o644)
        self.assertFalse(self.sender.available())

    def test_unknown_extension_version_is_unchanged(self):
        extension = Path(self.temp.name)/'extension'
        extension.mkdir()
        (extension/'package.json').write_text(json.dumps(dict(publisher='Anthropic', version='999.0.0')))
        (extension/'extension.js').write_text('original vendor code')
        with self.assertRaises(ValueError):
            install(extension)
        self.assertEqual((extension/'extension.js').read_text(), 'original vendor code')


if __name__ == '__main__':
    unittest.main()
