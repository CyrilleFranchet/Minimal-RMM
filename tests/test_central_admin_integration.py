"""Exercise workspace and central administration over real loopback HTTP."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

from rmm_settings import SettingsStore
from workspace_service import WorkspaceUpstream

ROOT = Path(__file__).resolve().parents[1]


class CentralAdministrationIntegrationTests(unittest.TestCase):
    def test_workspace_admin_settings_round_trip(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            sockets = [socket.socket() for _ in range(3)]
            for listener in sockets:
                listener.bind(('127.0.0.1', 0))
            admin, beacon, workspace = [listener.getsockname()[1] for listener in sockets]
            for listener in sockets:
                listener.close()
            central_file = root / 'central.json'
            workspace_file = root / 'workspace.json'
            profile = root / 'profiles' / 'cloudflared'
            profile.mkdir(parents=True)
            (profile / 'profile.json').write_text(json.dumps({
                'schema': 'minimal-rmm-profile-v1', 'name': 'cloudflared', 'version': 'test',
                'entrypoint': 'runner.py', 'command': [sys.executable, '{entrypoint}'],
            }))
            (profile / 'runner.py').write_text('''
import json, os, time
config = json.loads(os.environ['RMM_PROFILE_CONFIG_JSON'])
url = config['public_url'] if config.get('mode') == 'named' and config.get('token') == 'tunnel-secret' else 'https://quick.trycloudflare.com'
print(json.dumps({'event': 'ready', 'public_url': url}), flush=True)
time.sleep(60)
''')
            SettingsStore(central_file, 'server', environment={}).update({'settings': {
                'RMM_ADMIN_PORT': admin, 'RMM_BEACON_PORT': beacon,
                'RMM_API_TOKEN': 'central-admin', 'RMM_BEACON_SECRET': 'beacon-secret',
                'RMM_WORKSPACES': {'alice': 'workspace-secret'}, 'RMM_PROFILE_AUTOSTART': False,
                'RMM_PROFILES_DIR': str(profile.parent),
            }})
            SettingsStore(workspace_file, 'workspace', environment={}).update({'settings': {
                'RMM_C2_URL': f'http://127.0.0.1:{admin}', 'RMM_WORKSPACE_ID': 'alice',
                'RMM_WORKSPACE_TOKEN': 'workspace-secret', 'RMM_WORKSPACE_LOCAL_TOKEN': 'local-secret',
                'RMM_CENTRAL_ADMIN_TOKEN': 'central-admin', 'RMM_WORKSPACE_PORT': workspace,
            }})
            env = {k: v for k, v in os.environ.items() if not k.startswith('RMM_')}
            env['RMM_LOG_DIR'] = str(root / 'logs')
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def request(port, path, token, body=None, method=None):
                data = None if body is None else json.dumps(body).encode()
                req = urllib.request.Request(f'http://127.0.0.1:{port}/api/v1/{path}', data=data,
                    headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
                    method=method or ('PATCH' if body is not None else 'GET'))
                with opener.open(req, timeout=3) as response:
                    return json.load(response)

            with tempfile.TemporaryFile(mode='w+') as output:
                processes = []
                try:
                    processes.append(subprocess.Popen([sys.executable, str(ROOT / 'server_rmm.py'),
                        '--config', str(central_file)], cwd=root, env=env, stdout=output, stderr=output))
                    processes.append(subprocess.Popen([sys.executable, str(ROOT / 'workspace_service.py'),
                        '--config', str(workspace_file), '--data-dir', str(root / 'workspace-data')],
                        cwd=root, env=env, stdout=output, stderr=output))
                    deadline = time.monotonic() + 15
                    while True:
                        try:
                            central = request(workspace, 'central/settings', 'local-secret')
                            break
                        except (OSError, urllib.error.URLError) as exc:
                            if isinstance(exc, urllib.error.HTTPError):
                                exc.close()
                            if any(p.poll() is not None for p in processes) or time.monotonic() >= deadline:
                                output.seek(0)
                                self.fail('services did not become ready: ' + output.read())
                            time.sleep(.1)
                    self.assertEqual(central['scope'], 'server')
                    quick = request(workspace, 'central/profile', 'local-secret', {'name': 'cloudflared'}, 'POST')
                    self.assertIn('quick.trycloudflare.com', json.dumps(quick))
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        request(workspace, 'central/settings', 'wrong-token')
                    self.assertEqual(error.exception.code, 401)
                    error.exception.close()
                    upstream = WorkspaceUpstream(f'http://127.0.0.1:{admin}', 'alice', 'workspace-secret')
                    try:
                        status, _, _ = upstream.request('GET', '/api/v1/settings', admin_token='wrong-admin')
                        self.assertEqual(status, 401)
                        status, _, _ = upstream.request('POST', '/api/v1/profile', {'stop': True})
                        self.assertEqual(status, 403)
                    finally:
                        upstream.close()
                    request(workspace, 'central/settings', 'local-secret', {'settings': {'RMM_CLOUDFLARE_MODE': 'named'}})
                    with self.assertRaises(urllib.error.HTTPError) as invalid:
                        request(workspace, 'central/profile', 'local-secret', {'name': 'cloudflared'}, 'POST')
                    self.assertEqual(invalid.exception.code, 400)
                    invalid.exception.close()
                    running = request(workspace, 'transport', 'local-secret')
                    self.assertIn('quick.trycloudflare.com', json.dumps(running))
                    result = request(workspace, 'central/settings', 'local-secret', {'settings': {
                        'RMM_CLOUDFLARE_MODE': 'named', 'RMM_CLOUDFLARE_TOKEN': 'tunnel-secret',
                        'RMM_CLOUDFLARE_PUBLIC_URL': 'https://beacon.example.com'}})
                    self.assertNotIn('tunnel-secret', json.dumps(result))
                    rows = {row['key']: row for row in result['settings']}
                    self.assertFalse(rows['RMM_CLOUDFLARE_MODE']['restart_required'])
                    named = request(workspace, 'central/profile', 'local-secret', {'name': 'cloudflared'}, 'POST')
                    self.assertIn('https://beacon.example.com', json.dumps(named))
                    self.assertNotIn('tunnel-secret', json.dumps(named))
                    saved = json.loads(central_file.read_text())['settings']
                    self.assertEqual(saved['RMM_CLOUDFLARE_MODE'], 'named')
                    self.assertEqual(saved['RMM_CLOUDFLARE_TOKEN'], 'tunnel-secret')
                    local = request(workspace, 'settings', 'local-secret')
                    self.assertEqual(local['scope'], 'workspace')
                    self.assertNotIn('central-admin', json.dumps(local))
                finally:
                    for process in processes:
                        process.terminate()
                    for process in processes:
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()


if __name__ == '__main__':
    unittest.main()
