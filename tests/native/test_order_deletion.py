"""Delete whole terminal orders through the typed action and real resource requests."""
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from windmill_factory import attachments, actions, core, entry, store
from test_process_files import ProcessServices


class Records(ProcessServices):
    def do_DELETE(self):
        key = self.path.split('/resources/delete/')[-1]
        if key in self.server.records:
            del self.server.records[key]
            return self.reply(True)
        self.reply(None, 404)


@pytest.fixture
def records(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'DATA', tmp_path)
    monkeypatch.setattr(core, 'LOCK', store.FileLock(tmp_path / 'lock'))
    with ThreadingHTTPServer(('127.0.0.1', 0), Records) as server:
        monkeypatch.setenv('BASE_INTERNAL_URL', f'http://127.0.0.1:{server.server_port}')
        monkeypatch.setenv('WM_TOKEN', 'fixture')
        server.records = {}
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01})
        thread.start()
        store.invalidate()
        try:
            for id in ('alpha', 'beta'):
                core.put('factories', id, {'id': id, 'name': id, 'project_id': id})
            yield tmp_path
        finally:
            server.shutdown()
            thread.join()
            store.invalidate()


def run(id, state='stopped', **extra):
    value = {'id': id, 'factory_id': 'alpha', 'order_id': 'order', 'task': 'Build a login',
             'created': int(id[-1]), 'state': state, **extra}
    core.put('runs', id, value)
    core.put('steps', 'step-'+id, {'id': 'step-'+id, 'run_id': id})
    return value


def delete(factory='alpha', task='Build a login'):
    return entry.call('delete_order', {'factory_id': factory, 'order_id': 'order', 'value': {'task': task}})


def test_removes_all_attempts_and_process_chats_but_preserves_git_and_other_orders(records):
    run('run1')
    run('run2', 'completed', parent_run_id='run1')
    run('run3', order_id='other', factory_id='beta')
    chats = records / 'coaching'
    chats.mkdir()
    for id, scope in [('a'*32, 'process'), ('b'*32, 'factory')]:
        (chats / (id+'.json')).write_text(json.dumps({'id': id, 'scope': scope, 'run_id': 'run1',
            'factory_id': 'alpha', 'messages': [{'role': 'user', 'content': 'Question'}]}))
    repo = records / 'repository'
    repo.mkdir()
    core.git(repo, 'init', '-q')
    (repo / 'README.md').write_text('Keep the delivered project')
    core.git(repo, 'add', '.')
    core.git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'Delivery')
    sha = core.git(repo, 'rev-parse', 'HEAD')
    for order in ('order', 'other'):
        attachments.folder(order).mkdir(parents=True)
        (attachments.folder(order) / 'file').write_text('Screenshot')
    result = delete()
    assert result == {'data': {'deleted': 'order', 'run_ids': ['run1', 'run2']}}
    assert not attachments.folder('order').exists() and attachments.folder('other').exists()
    assert [r['id'] for r in core.all_items('runs')] == ['run3']
    assert [s['id'] for s in core.all_items('steps')] == ['step-run3']
    assert not (chats / ('a'*32+'.json')).exists()
    assert (chats / ('b'*32+'.json')).exists()
    assert core.git(repo, 'rev-parse', 'HEAD') == sha
    assert core.git(repo, 'status', '--porcelain') == ''
    assert 'already deleted' in delete()['error']['detail']


@pytest.mark.parametrize('state', ['running', 'queued', 'awaiting_approval', 'needs_input', 'budget_paused'])
def test_active_attempts_are_rejected_without_partial_deletion(records, state):
    run('run1')
    run('run2', state)
    assert 'Stop all active' in delete()['error']['detail']
    assert len(core.all_items('runs')) == len(core.all_items('steps')) == 2


@pytest.mark.parametrize('reference', [
    {'run_inputs': [{'run_id': 'run1'}]}, {'experiment_source': {'run_id': 'run1'}}, {'parent_run_id': 'run1'},
])
def test_referenced_results_cannot_be_deleted(records, reference):
    run('run1')
    run('run2', order_id='dependent', **reference)
    assert 'Another order' in delete()['error']['detail']
    assert len(core.all_items('runs')) == 2


def test_confirmation_and_factory_scope_are_validated(records):
    run('run1')
    assert 'changed' in delete(task='Old title')['error']['detail']
    assert 'not found' in delete(factory='beta')['error']['detail']
    assert len(core.all_items('runs')) == 1


def test_pending_delivery_check_cannot_be_deleted(records):
    run('run1', 'completed', flow={'routing': {'start': 'handoff'}})
    assert 'delivery check' in delete()['error']['detail']
    assert len(core.all_items('runs')) == 1


def test_archive_keeps_attempts_and_evidence_and_does_not_hide_retries(records):
    # GIVEN a stopped order and a held delivery
    run('run1', flow={}, provider={})
    run('run2', 'completed', order_id='other', release_decision={'target': 'stop'})
    # WHEN archived through the native action, including a repeated request
    for rid in ('run1', 'run1', 'run2'):
        entry.call('archive_order', {'run_id': rid})
    run('run3')
    store.invalidate()
    # THEN history and evidence survive and the new attempt remains visible
    assert actions.run_summary(core.public_run(core.get('runs', 'run1')))['archived']
    assert core.get('runs', 'run2')['archived']
    assert core.get('steps', 'step-run1')['run_id'] == 'run1'
    assert not core.get('runs', 'run3').get('archived')


@pytest.mark.parametrize('closed', [True, False])
def test_archives_a_completed_order_only_after_its_pull_request_was_closed(records, monkeypatch, closed):
    run('run1', 'completed', flow={}, provider={}, pr_url='https://github.com/org/app/pull/1')
    monkeypatch.setattr(actions.publication, '_request_action', lambda *_: 'Closed' if closed else 'Draft')
    result = entry.call('archive_order', {'run_id': 'run1'})
    assert bool(core.get('runs', 'run1').get('archived')) is closed
    assert closed or 'closed pull requests' in result['error']['detail']


@pytest.mark.parametrize('state', ['running', 'awaiting_approval', 'completed'])
def test_cannot_archive_active_or_successful_orders(records, state):
    run('run1', state)
    result = entry.call('archive_order', {'run_id': 'run1'})
    assert 'Only stopped' in result['error']['detail']
    assert not core.get('runs', 'run1').get('archived')
