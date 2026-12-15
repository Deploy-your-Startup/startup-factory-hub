"""Approval through the real Coach API writes Git; database settings cannot shadow it."""

import json
import threading
from copy import deepcopy
from http.server import ThreadingHTTPServer

import pytest
import yaml

from windmill_factory import actions, coach, core, factory_config, store
from test_coach_contracts import Services, commit


class ProcessServices(Services):
    def do_POST(self):
        if self.path.endswith('/resources/create'):
            data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            self.server.records[data['path']] = data['value']
            return self.reply(True)
        super().do_POST()


@pytest.fixture
def connected(tmp_path, monkeypatch):
    data = tmp_path / 'data'
    data.mkdir()
    monkeypatch.setattr(core, 'DATA', data)
    monkeypatch.setattr(core, 'LOCK', store.FileLock(data / 'lock'))
    with ThreadingHTTPServer(('127.0.0.1', 0), ProcessServices) as server:
        url = f'http://127.0.0.1:{server.server_port}'
        monkeypatch.setenv('BASE_INTERNAL_URL', url)
        monkeypatch.setenv('WM_TOKEN', 'fixture')
        server.records = {}
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .02})
        thread.start()
        store.invalidate()
        core.put('settings', 'provider', {'name': 'Fixture', 'model': 'fixture', 'base_url': url + '/v1'})
        for name in ('portfolio', 'alpha', 'beta'):
            source = tmp_path / name
            source.mkdir()
            core.git(source, 'init', '-q', '-b', 'main')
            (source / 'README.md').write_text(name)
            if name == 'portfolio':
                (source / 'factory.yaml').write_text('version: 1\nextends: hub\nworkflows:\n  feature:\n    limits: {rework: 3}\n')
                (source / 'projects.yaml').write_text('projects: []\n')
                sha = commit(source)
                core.put('settings', 'project_registry', {'source': str(source), 'ref': 'main', 'sha': sha})
            else:
                (source / 'factory.yaml').write_text('version: 1\nextends: hub\nworkflows: {feature: {limits: {rework: 3}}}\n')
                (source / 'startup-interface.yaml').write_text('version: 1\nactions:\n  checks.test: {argv: [python3, -c, "print(123)"]}\n')
                sha = commit(source)
                project = {'id': name, 'name': name, 'source': str(source), 'ref': 'main', 'sha': sha, 'allowed_paths': ['app/**']}
                core.mirror(project).parent.mkdir(exist_ok=True)
                core.command(['git', 'clone', '--quiet', '--bare', str(source), str(core.mirror(project))])
                core.put('projects', name, project)
                core.put('factories', name, {'id': name, 'name': name, 'project_id': name, 'config': core.CONFIG_PATH.read_text()})
        server.proposal = {'reply': 'Vorschlag vorbereitet.', 'patch': {'limits': {'rework': 2}}}
        try:
            yield server, tmp_path
        finally:
            server.shutdown()
            thread.join()
            store.invalidate()


def test_template_approval_changes_only_template_and_existing_startups_stay_independent(connected):
    # GIVEN two different repositories and an obsolete DB override.
    server, root = connected
    old = core.get('factories', 'alpha')
    legacy = yaml.safe_load(old['config'])
    legacy['limits']['rework'] = 7
    old['config'] = yaml.safe_dump(legacy)
    core.put('factories', 'alpha', old)
    before = factory_config.read('alpha')
    frozen = deepcopy(before)
    head = core.git(root / 'portfolio', 'rev-parse', 'HEAD')
    # WHEN a proposal is prepared, no repository or active flow changes.
    session = coach.discuss('Zwei Nacharbeiten für alle Startups', factory_id='alpha', process_scope='shared')
    assert not session['proposal']['error']
    change = session['proposal']['process_change']
    assert change['base'] == head and set(change['files']) == {'factory.yaml'}
    assert core.git(root / 'portfolio', 'rev-parse', 'HEAD') == head
    assert yaml.safe_load(factory_config.read('alpha')['content'])['limits']['rework'] == 3
    # THEN approval changes the template; both existing projects retain their own process.
    saved = coach.apply(session['id'], session['proposal']['id'])
    assert saved['process_commit'] == core.git(root / 'portfolio', 'rev-parse', 'HEAD')
    assert coach.apply(session['id'], session['proposal']['id'])['process_commit'] == saved['process_commit']
    assert core.git(root / 'portfolio', 'diff', '--name-only', head, 'HEAD') == 'factory.yaml'
    for name in ('alpha', 'beta'):
        assert (root / name / 'factory.yaml').exists()
        assert yaml.safe_load(factory_config.read(name)['content'])['limits']['rework'] == 3
    assert core.get('factories', 'alpha')['config'] == old['config']
    assert frozen == before


def test_startup_process_changes_independently_of_template_and_other_projects(connected):
    server, root = connected
    session = coach.discuss('Nur Alpha braucht zwei Nacharbeiten', factory_id='alpha', process_scope='startup')
    assert not session['proposal']['error']
    coach.apply(session['id'], session['proposal']['id'])
    value = yaml.safe_load((root / 'alpha/factory.yaml').read_text())
    assert value['workflows']['feature']['limits'] == {'rework': 2}
    assert not value['workflows']['feature'].get('stations')
    assert yaml.safe_load((root / 'beta/factory.yaml').read_text())['workflows']['feature']['limits']['rework'] == 3
    common = root / 'portfolio/factory.yaml'
    common.write_text(common.read_text() + '    acceptance: local\n')
    commit(common.parent)
    store.invalidate()
    assert yaml.safe_load(factory_config.read('alpha')['content'])['acceptance'] == 'plan'
    assert yaml.safe_load(factory_config.read('alpha')['content'])['limits']['rework'] == 2
    assert yaml.safe_load(factory_config.read('beta')['content'])['limits']['rework'] == 3


def test_changed_git_branch_rejects_old_approval(connected):
    server, root = connected
    session = coach.discuss('Ändere gemeinsame Limits', factory_id='alpha', process_scope='shared')
    (root / 'portfolio/README.md').write_text('Concurrent change')
    current = commit(root / 'portfolio')
    with pytest.raises(factory_config.Conflict):
        coach.apply(session['id'], session['proposal']['id'])
    assert core.git(root / 'portfolio', 'rev-parse', 'HEAD') == current
    assert yaml.safe_load((root / 'portfolio/factory.yaml').read_text())['workflows']['feature']['limits']['rework'] == 3


def test_dirty_checkout_is_not_overwritten_or_marked_applied(connected):
    server, root = connected
    session = coach.discuss('Ändere gemeinsame Limits', factory_id='alpha', process_scope='shared')
    file = root / 'portfolio/factory.yaml'
    file.write_text(file.read_text() + '# local work\n')
    with pytest.raises(ValueError, match='nicht gespeichert'):
        coach.apply(session['id'], session['proposal']['id'])
    assert file.read_text().endswith('# local work\n')
    assert not coach.read(session['id']).get('applied_revision')


def test_manual_editor_uses_same_git_path(connected):
    server, root = connected
    current = factory_config.read('alpha')
    value = yaml.safe_load(current['content'])
    value['stations']['review']['instructions'] = 'Check boundary conditions'
    request = actions.FactoryEdit(content=yaml.safe_dump(value), revision=current['revision'], process_scope='startup', preview=True)
    preview = actions.edit_factory_config(request, 'alpha')
    assert 'instructions: Check boundary conditions' in preview['process_change']['diff']
    assert 'instructions' not in (root / 'alpha/factory.yaml').read_text()
    request.preview = False
    saved = actions.edit_factory_config(request, 'alpha')
    assert saved['commit'] == core.git(root / 'alpha', 'rev-parse', 'HEAD')
    assert yaml.safe_load(factory_config.read('alpha')['content'])['stations']['review']['instructions'] == 'Check boundary conditions'


def test_startup_change_cannot_use_another_projects_actions(connected):
    server, root = connected
    interface = root / 'alpha/startup-interface.yaml'
    interface.write_text(interface.read_text() + '  setup.alpha: {argv: [python3, -V]}\n')
    commit(interface.parent)
    store.invalidate()
    server.proposal = {'reply': 'Nur Alpha kennt diese Aktion.', 'patch': {'stations': {'verify': {'setup': ['setup.alpha']}}}}
    head = core.git(root / 'beta', 'rev-parse', 'HEAD')
    session = coach.discuss('Setup für Beta', factory_id='beta', process_scope='startup')
    assert 'setup.alpha' in session['proposal']['error']
    with pytest.raises(ValueError):
        coach.apply(session['id'], session['proposal']['id'])
    assert core.git(root / 'beta', 'rev-parse', 'HEAD') == head


def test_chat_initialization_copies_template_and_creates_interface_after_approval(connected):
    server, root = connected
    (root / 'alpha/startup-interface.yaml').unlink()
    (root / 'alpha/factory.yaml').unlink()
    commit(root / 'alpha')
    store.invalidate()
    server.proposal = {'reply': 'Testschnittstelle vorbereiten.', 'patch': {'interface_additions': {'actions': {'checks.test': {'argv': ['python3', '-V']}}}}}
    session = coach.discuss('Testschnittstelle anlegen', factory_id='alpha', process_scope='startup')
    assert not session['proposal']['error']
    assert set(session['proposal']['process_change']['files']) == {'startup-interface.yaml', 'factory.yaml'}
    assert not (root / 'alpha/startup-interface.yaml').exists()
    coach.apply(session['id'], session['proposal']['id'])
    assert yaml.safe_load((root / 'alpha/startup-interface.yaml').read_text())['actions']['checks.test']['argv'] == ['python3', '-V']
    assert yaml.safe_load((root / 'alpha/factory.yaml').read_text())['workflows']['feature']['limits']['rework'] == 3


def test_template_edit_preserves_explicit_publish_opt_out(connected):
    server, root = connected
    common = root / 'portfolio/factory.yaml'
    common.write_text(common.read_text() + '    publish: {mode: none}\n')
    commit(common.parent)
    store.invalidate()
    session = coach.discuss('Zwei Nacharbeiten', factory_id='alpha', process_scope='shared')
    assert not session['proposal']['error']
    coach.apply(session['id'], session['proposal']['id'])
    result = yaml.safe_load(common.read_text())
    assert result['workflows']['feature']['publish']['mode'] == 'none'
    assert result['workflows']['feature']['limits']['rework'] == 2


def test_template_editor_uses_template_even_when_startup_has_other_settings(connected):
    server, root = connected
    own = root / 'alpha/factory.yaml'
    own.write_text('version: 1\nextends: hub\nworkflows: {feature: {limits: {rework: 1}}}\n')
    commit(own.parent)
    store.invalidate()
    server.proposal = {'reply': 'Vorlage anpassen.', 'patch': {'limits': {'rework': 1}}}
    session = coach.discuss('Vorlage auf eine Nacharbeit', factory_id='alpha', process_scope='shared')
    assert not session['proposal']['error']
    assert 'rework: 3' in session['proposal']['diff'] and 'rework: 1' in session['proposal']['diff']
    coach.apply(session['id'], session['proposal']['id'])
    assert yaml.safe_load((root / 'portfolio/factory.yaml').read_text())['workflows']['feature']['limits']['rework'] == 1
    assert yaml.safe_load((root / 'beta/factory.yaml').read_text())['workflows']['feature']['limits']['rework'] == 3


def test_manual_approval_is_bound_to_previewed_template_commit(connected):
    from windmill_factory.errors import ActionError as HTTPException

    server, root = connected
    current = factory_config.read('alpha')
    value = yaml.safe_load(current['content'])
    value['limits']['rework'] = 2
    request = actions.FactoryEdit(content=yaml.safe_dump(value), revision=current['revision'], process_scope='shared', preview=True)
    preview = actions.edit_factory_config(request, 'alpha')
    request.process_digest = preview['process_change']['digest']
    (root / 'portfolio/README.md').write_text('Template changed after preview')
    head = commit(root / 'portfolio')
    store.invalidate()
    request.preview = False
    with pytest.raises(HTTPException) as error:
        actions.edit_factory_config(request, 'alpha')
    assert error.value.status_code == 409
    assert core.git(root / 'portfolio', 'rev-parse', 'HEAD') == head


def test_local_skills_require_explicit_hub_selection_before_git_can_use_them(connected):
    from windmill_factory import contracts, local_skills

    server, root = connected
    skills = root / 'private-skills'
    skill = skills / 'guide/SKILL.md'
    skill.parent.mkdir(parents=True)
    skill.write_text('Private guide for this operator')
    local_skills.sync(core.DATA, [skills])
    key = local_skills.catalog(core.DATA)[0]['id']
    current = factory_config.read('alpha')
    request = actions.FactoryEdit(revision=current['revision'], stage='review', selection={'skills': [key]}, preview=True)
    preview = actions.edit_factory_config(request, 'alpha')
    assert preview['process_change']['skill_grants'] == [key]
    assert not core.get('projects', 'alpha').get('local_skill_grants')
    request.process_digest = preview['process_change']['digest']
    request.preview = False
    actions.edit_factory_config(request, 'alpha')
    project = core.get('projects', 'alpha')
    assert project['local_skill_grants'] == [key]
    flow, _ = contracts.snapshot(project, project['sha'], yaml.safe_load(factory_config.read('alpha')['content']))
    assert flow['stations']['review']['skills'] == [key]
    # Copying the approved YAML to another repository cannot copy the private authorization.
    (root / 'beta/factory.yaml').write_text((root / 'alpha/factory.yaml').read_text())
    commit(root / 'beta')
    store.invalidate()
    copied = factory_config.read('beta')
    project = core.get('projects', 'beta')
    with pytest.raises(ValueError, match='im Hub'):
        contracts.snapshot(project, project['sha'], yaml.safe_load(copied['content']))


def test_chat_cannot_reconnect_and_write_another_process_in_one_approval(connected):
    server, root = connected
    server.proposal = {'reply': 'Neues Ziel und Prozess.', 'factory': {'project_id': 'beta'}, 'patch': {'limits': {'rework': 2}}}
    heads = {name: core.git(root / name, 'rev-parse', 'HEAD') for name in ('alpha', 'beta')}
    session = coach.discuss('Beta verbinden und Prozess anpassen', factory_id='alpha')
    assert session['proposal']['error']
    with pytest.raises(ValueError):
        coach.apply(session['id'], session['proposal']['id'])
    assert core.get('factories', 'alpha')['project_id'] == 'alpha'
    for name, head in heads.items():
        assert core.git(root / name, 'rev-parse', 'HEAD') == head
