"""Real browser → Windmill → approved process files, using isolated local repositories."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
DATA = Path(os.environ.get('PROCESS_TEST_DATA', ROOT / '.local/process-test')).resolve()
os.environ.update(WM_WORKSPACE='factory-process-test', FACTORY_DATA=str(DATA),
                  WM_TOKEN=(DATA / 'native-admin-token').read_text().strip())
from windmill_factory import core, store  # noqa: E402


def call(name, **payload):
    job = store.request('POST', store.api('/jobs/run/p/f/factory/' + name), {'payload': json.dumps(payload)})
    for _ in range(240):
        value = store.request('GET', store.api('/jobs_u/get/' + job))
        if 'success' in value:
            assert value['success'], value.get('result')
            result = value.get('result')
            if result == 'WINDMILL_TOO_BIG':
                result = store.request('GET', store.api('/jobs_u/completed/get_result/' + job))
            assert 'error' not in result, result
            return result.get('data', result)
        time.sleep(.25)
    raise AssertionError('Windmill job timed out')


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(value).encode())

    def do_GET(self):
        self.reply({'data': [{'id': 'process-fixture'}]})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if not request['messages'][0]['content'].startswith('You are the Startup Factory configuration adviser'):
            return self.reply({'choices': [{'message': {'role': 'assistant', 'content': 'OK'}}]})
        message = request['messages'][-1]['content']
        patch = {'limits': {'rework': 1 if 'Startup' in message else 2}}
        context = json.loads(request['messages'][1]['content'])
        if 'Liveprüfung' in message:
            patch = {'stations': {'review': {'label': 'Liveprüfung'}}}
        if setup := context.get('initialization'):
            # External model stand-in: derive the command from actual repository evidence.
            package = json.loads('\n'.join(setup['documents']['package.json']['items']))
            patch = {}
            if 'startup-interface.yaml' in setup['missing_files']:
                patch['interface_additions'] = {'actions': {'checks.test': {'argv': shlex.split(package['scripts']['test'])}}}

        self.reply({'choices': [{'message': {'role': 'assistant', 'content': json.dumps({'reply': 'Dateiänderung vorbereitet.', 'patch': patch})}}]})


def main():
    folder = Path(tempfile.mkdtemp(prefix='git-process-', dir=DATA))
    with ThreadingHTTPServer(('127.0.0.1', 0), Model) as model:
        threading.Thread(target=model.serve_forever, daemon=True).start()
        call('connect_provider', value={'name': 'Process fixture', 'protocol': 'openai',
             'base_url': f'http://127.0.0.1:{model.server_port}/v1', 'model': 'process-fixture', 'api_key': 'synthetic'})
        common = folder / 'portfolio'
        common.mkdir()
        core.git(common, 'init', '-q', '-b', 'main')
        (common / 'projects.yaml').write_text('projects: []\n')
        def commit(repo):
            core.git(repo, 'add', '.')
            core.git(repo, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'Fixture')
        commit(common)
        call('save_project_registry', value={'source': str(common), 'ref': 'main'})
        rows = []
        for name in ('Alpha', 'Beta', 'New project', 'Missing process', 'Missing interface'):
            source = folder / name.lower()
            source.mkdir()
            core.git(source, 'init', '-q', '-b', 'main')
            (source / 'factory.yaml').write_text('version: 1\nextends: hub\nworkflows: {feature: {limits: {rework: 3}}}\n')
            (source / 'startup-interface.yaml').write_text('version: 1\nactions:\n  checks.test: {argv: [python3, -V]}\n')
            (source / 'package.json').write_text(json.dumps({'scripts': {'test': './scripts/check --ci'}}))
            (source / 'README.md').write_text('Test this project with ./scripts/check --ci.\n')
            (source / 'scripts').mkdir()
            (source / 'scripts/check').write_text('#!/bin/sh\ntouch executed-during-setup\n')
            (source / 'scripts/check').chmod(0o755)
            missing = []
            if name in ('New project', 'Missing process'):
                missing.append('factory.yaml')
            if name in ('New project', 'Missing interface'):
                missing.append('startup-interface.yaml')
            for filename in missing:
                (source / filename).unlink()
            commit(source)
            factory = call('create_factory', value={'name': name})
            project = call('project', value={'factory_id': factory['id'], 'name': name, 'source': str(source), 'ref': 'main', 'allowed_paths': ['app.py']})
            rows.append({'factory': factory['id'], 'source': str(source), 'project': project['id'], 'missing': missing})
        fixture = DATA / 'process-browser.json'
        fixture.write_text(json.dumps({'common': str(common), 'projects': rows}))
        fixture.chmod(0o600)
        ui = subprocess.Popen(['node', 'scripts/serve-ui.mjs'], cwd=ROOT,
                              env={**os.environ, 'PORT': '8877', 'WM_WORKSPACE': 'factory-process-test'}, stdout=subprocess.DEVNULL)
        try:
            subprocess.run(['node', 'tests/process-files-browser.cjs'], cwd=ROOT,
                           env={**os.environ, 'PROCESS_TEST_DATA': str(DATA)}, check=True)
        finally:
            ui.terminate()
            ui.wait(timeout=10)
            model.shutdown()
    print('PASS native process approval, registry-only workspace and independent startup processes', flush=True)


if __name__ == '__main__':
    main()
