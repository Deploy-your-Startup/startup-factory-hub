"""Approval through the real Coach API writes Git; database settings cannot shadow it."""

import json
import threading
from copy import deepcopy
from http.server import ThreadingHTTPServer

import pytest
import yaml

from windmill_factory import actions, coach, contracts, core, factory_config, process_files, store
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
                (source / 'projects.yaml').write_text('projects: []\n')
                sha = commit(source)
                core.put('settings', 'project_registry', {'source': str(source), 'ref': 'main', 'sha': sha})
            else:
                (source / 'factory.yaml').write_text('version: 1\nextends: hub\nworkflows: {feature: {limits: {rework: 3}}}\n')
                (source / 'factory-interface.yaml').write_text('version: 1\nactions:\n  checks.test: {argv: [python3, -c, "print(123)"]}\n')
                sha = commit(source)
                project = {'id': name, 'name': name, 'source': str(source), 'ref': 'main', 'sha': sha, 'allowed_paths': ['app/**']}
                core.mirror(project).parent.mkdir(exist_ok=True)
                core.command(['git', 'clone', '--quiet', '--bare', str(source), str(core.mirror(project))])
                core.put('projects', name, project)
                core.put('factories', name, {'id': name, 'name': name, 'project_id': name, 'config': core.CONFIG_PATH.read_text()})
        server.proposal = {'reply': 'Proposal prepared.', 'patch': {'limits': {'rework': 2}}}
        try:
            yield server, tmp_path
        finally:
            server.shutdown()
            thread.join()
            store.invalidate()


def test_approval_writes_only_startup_and_legacy_database_settings_remain_a_draft(connected):
    # GIVEN two different repositories and an obsolete DB override.
    server, root = connected
    old = core.get('factories', 'alpha')
    legacy = yaml.safe_load(old['config'])
    legacy['limits']['rework'] = 7
    old['config'] = yaml.safe_dump(legacy)
    core.put('factories', 'alpha', old)
    before = factory_config.read('alpha')
    frozen = deepcopy(before)
    head = core.git(root / 'alpha', 'rev-parse', 'HEAD')
    registry_head = core.git(root / 'portfolio', 'rev-parse', 'HEAD')
    # WHEN a proposal is prepared, no repository or active flow changes.
    session = coach.discuss('Two rework rounds for this startup', factory_id='alpha')
    assert not session['proposal']['error']
    change = session['proposal']['process_change']
    assert change['base'] == head and set(change['files']) == {'factory.yaml'}
    assert core.git(root / 'alpha', 'rev-parse', 'HEAD') == head
    assert yaml.safe_load(factory_config.read('alpha')['content'])['limits']['rework'] == 3
    # THEN approval changes only this startup, without creating any workspace process file.
    saved = coach.apply(session['id'], session['proposal']['id'])
    assert saved['process_commit'] == core.git(root / 'alpha', 'rev-parse', 'HEAD')
    assert coach.apply(session['id'], session['proposal']['id'])['process_commit'] == saved['process_commit']
    assert core.git(root / 'alpha', 'diff', '--name-only', head, 'HEAD') == 'factory.yaml'
    assert yaml.safe_load(factory_config.read('alpha')['content'])['limits']['rework'] == 2
    assert yaml.safe_load(factory_config.read('beta')['content'])['limits']['rework'] == 3
    assert core.git(root / 'portfolio', 'rev-parse', 'HEAD') == registry_head
    assert not (root / 'portfolio/factory.yaml').exists()
    assert core.get('factories', 'alpha')['config'] == old['config']
    assert saved['proposal'] and frozen == before


def test_startup_process_ignores_obsolete_workspace_yaml_and_other_projects(connected):
    server, root = connected
    session = coach.discuss('Only Alpha needs two rework rounds', factory_id='alpha', process_scope='startup')
    assert not session['proposal']['error']
    coach.apply(session['id'], session['proposal']['id'])
    value = yaml.safe_load((root / 'alpha/factory.yaml').read_text())
    assert value['workflows']['feature']['limits'] == {'rework': 2}
    assert not value['workflows']['feature'].get('stations')
    assert yaml.safe_load((root / 'beta/factory.yaml').read_text())['workflows']['feature']['limits']['rework'] == 3
    common = root / 'portfolio/factory.yaml'
    common.write_text('version: 1\nextends: hub\nworkflows: {feature: {acceptance: local}}\n')
    commit(common.parent)
    store.invalidate()
    assert yaml.safe_load(factory_config.read('alpha')['content'])['acceptance'] == 'plan'
    assert yaml.safe_load(factory_config.read('alpha')['content'])['limits']['rework'] == 2
    assert yaml.safe_load(factory_config.read('beta')['content'])['limits']['rework'] == 3


def test_changed_git_branch_rejects_old_approval(connected):
    server, root = connected
    session = coach.discuss('Change the limits of this startup', factory_id='alpha', process_scope='startup')
    (root / 'alpha/README.md').write_text('Concurrent change')
    current = commit(root / 'alpha')
    with pytest.raises(factory_config.Conflict):
        coach.apply(session['id'], session['proposal']['id'])
    assert core.git(root / 'alpha', 'rev-parse', 'HEAD') == current
    assert yaml.safe_load((root / 'alpha/factory.yaml').read_text())['workflows']['feature']['limits']['rework'] == 3
    assert not (root / 'portfolio/factory.yaml').exists()


def test_dirty_checkout_is_not_overwritten_or_marked_applied(connected):
    server, root = connected
    session = coach.discuss('Change the limits of this startup', factory_id='alpha', process_scope='startup')
    file = root / 'alpha/factory.yaml'
    file.write_text(file.read_text() + '# local work\n')
    with pytest.raises(ValueError, match='not saved'):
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
    request.process_digest = preview['process_change']['digest']
    request.preview = False
    saved = actions.edit_factory_config(request, 'alpha')
    assert saved['commit'] == core.git(root / 'alpha', 'rev-parse', 'HEAD')
    assert yaml.safe_load(factory_config.read('alpha')['content'])['stations']['review']['instructions'] == 'Check boundary conditions'


def test_startup_change_cannot_use_another_projects_actions(connected):
    server, root = connected
    interface = root / 'alpha/factory-interface.yaml'
    interface.write_text(interface.read_text() + '  setup.alpha: {argv: [python3, -V]}\n')
    commit(interface.parent)
    store.invalidate()
    server.proposal = {'reply': 'Only Alpha knows this action.', 'patch': {'stations': {'verify': {'setup': ['setup.alpha']}}}}
    head = core.git(root / 'beta', 'rev-parse', 'HEAD')
    session = coach.discuss('Setup for Beta', factory_id='beta', process_scope='startup')
    assert 'setup.alpha' in session['proposal']['error']
    with pytest.raises(ValueError):
        coach.apply(session['id'], session['proposal']['id'])
    assert core.git(root / 'beta', 'rev-parse', 'HEAD') == head


def test_chat_initialization_creates_own_files_without_workspace_template(connected):
    server, root = connected
    (root / 'alpha/factory-interface.yaml').unlink()
    (root / 'alpha/factory.yaml').unlink()
    commit(root / 'alpha')
    store.invalidate()
    server.proposal = {'reply': 'Prepare test interface.', 'patch': {'interface_additions': {'actions': {'checks.test': {'argv': ['python3', '-V']}}}}}
    session = coach.discuss('Create test interface', factory_id='alpha', process_scope='startup')
    assert not session['proposal']['error']
    assert set(session['proposal']['process_change']['files']) == {'factory-interface.yaml', 'factory.yaml'}
    assert not (root / 'alpha/factory-interface.yaml').exists()
    coach.apply(session['id'], session['proposal']['id'])
    assert yaml.safe_load((root / 'alpha/factory-interface.yaml').read_text())['actions']['checks.test']['argv'] == ['python3', '-V']
    assert yaml.safe_load((root / 'alpha/factory.yaml').read_text())['workflows']['feature'] == {}
    assert not (root / 'portfolio/factory.yaml').exists()


def test_startup_edit_preserves_explicit_publish_opt_out(connected):
    server, root = connected
    own = root / 'alpha/factory.yaml'
    value = yaml.safe_load(own.read_text())
    value['workflows']['feature']['publish'] = {'mode': 'none'}
    own.write_text(yaml.safe_dump(value))
    commit(own.parent)
    store.invalidate()
    session = coach.discuss('Two rework rounds', factory_id='alpha')
    assert not session['proposal']['error']
    coach.apply(session['id'], session['proposal']['id'])
    result = yaml.safe_load(own.read_text())
    assert result['workflows']['feature']['publish']['mode'] == 'none'
    assert result['workflows']['feature']['limits']['rework'] == 2


def test_old_shared_scope_is_rejected_by_chat_editor_and_saved_proposals(connected):
    from windmill_factory import process_files

    server, root = connected
    current = factory_config.read('alpha')
    heads = {name: core.git(root / name, 'rev-parse', 'HEAD') for name in ('portfolio', 'alpha', 'beta')}
    with pytest.raises(ValueError, match='startup repository'):
        coach.discuss('Change shared template', factory_id='alpha', process_scope='shared')
    with pytest.raises(ValueError, match='startup repository'):
        actions.edit_factory_config(actions.FactoryEdit(content=current['content'], revision=current['revision'], process_scope='shared'), 'alpha')
    obsolete = process_files.prepare('alpha', current['content'])
    obsolete['scope'] = 'shared'
    with pytest.raises(ValueError, match='startup repository'):
        process_files.apply('alpha', obsolete)
    for name, head in heads.items():
        assert core.git(root / name, 'rev-parse', 'HEAD') == head


def test_manual_approval_is_bound_to_exact_previewed_diff(connected):
    from windmill_factory.errors import ActionError as HTTPException

    server, root = connected
    current = factory_config.read('alpha')
    value = yaml.safe_load(current['content'])
    value['limits']['rework'] = 2
    request = actions.FactoryEdit(content=yaml.safe_dump(value), revision=current['revision'], preview=True)
    preview = actions.edit_factory_config(request, 'alpha')
    request.process_digest = preview['process_change']['digest']
    head = core.git(root / 'alpha', 'rev-parse', 'HEAD')
    value['limits']['rework'] = 1
    request.content = yaml.safe_dump(value)
    request.preview = False
    with pytest.raises(HTTPException) as error:
        actions.edit_factory_config(request, 'alpha')
    assert error.value.status_code == 409
    assert core.git(root / 'alpha', 'rev-parse', 'HEAD') == head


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
    with pytest.raises(ValueError, match='in the Hub'):
        contracts.snapshot(project, project['sha'], yaml.safe_load(copied['content']))


def test_chat_cannot_reconnect_and_write_another_process_in_one_approval(connected):
    server, root = connected
    server.proposal = {'reply': 'New target and process.', 'factory': {'project_id': 'beta'}, 'patch': {'limits': {'rework': 2}}}
    heads = {name: core.git(root / name, 'rev-parse', 'HEAD') for name in ('alpha', 'beta')}
    session = coach.discuss('Connect Beta and adjust process', factory_id='alpha')
    assert session['proposal']['error']
    with pytest.raises(ValueError):
        coach.apply(session['id'], session['proposal']['id'])
    assert core.get('factories', 'alpha')['project_id'] == 'alpha'
    for name, head in heads.items():
        assert core.git(root / name, 'rev-parse', 'HEAD') == head


@pytest.mark.parametrize('missing', [('factory.yaml',), ('factory-interface.yaml',), ('factory.yaml', 'factory-interface.yaml')])
def test_initialization_reports_missing_files_reads_project_and_preserves_existing_contract(connected, missing):
    server, root = connected
    repo = root / 'alpha'
    # Existing contracts can use project-specific action IDs, not just checks.test.
    if missing == ('factory.yaml',):
        interface = repo / 'factory-interface.yaml'
        interface.write_text(interface.read_text().replace('checks.test', 'checks.project'))
    if missing == ('factory-interface.yaml',):
        factory = repo / 'factory.yaml'
        value = yaml.safe_load(factory.read_text())
        value['workflows']['feature']['stations'] = {'verify': {'checks': ['checks.project']}}
        factory.write_text(yaml.safe_dump(value))
    existing = {name: (repo / name).read_bytes() for name in ('factory.yaml', 'factory-interface.yaml') if name not in missing}
    for name in missing:
        (repo / name).unlink()
    (repo / 'README.md').write_text('Run ./scripts/check --ci to test this project.\n')
    (repo / 'package.json').write_text('{"scripts":{"test":"./scripts/check --ci"}}')
    (repo / '.env').write_text('NEVER_SEND_THIS_SECRET')
    (repo / 'scripts').mkdir()
    (repo / 'scripts/check').write_text('#!/bin/sh\ntouch executed-during-setup\n')
    (repo / 'scripts/check').chmod(0o755)
    head = commit(repo)
    store.invalidate()
    view = actions.factory_view(core.get('factories', 'alpha'))
    assert view['process_setup']['missing_files'] == list(missing)
    assert not factory_config.read('alpha')['initialized']
    action = 'checks.project' if len(missing) == 1 else 'checks.test'
    patch = {'interface_additions': {'actions': {action: {'argv': ['./scripts/check', '--ci']}}}} if 'factory-interface.yaml' in missing else {'stations': {'verify': {'checks': [action]}}}
    server.proposal = {'reply': 'Project analyzed: test script from README.md and package.json.', 'patch': patch}
    session = actions.coach_message(actions.CoachRequest(factory_id='alpha', message='Initialize', initialize=True))
    proposal = session['proposal']
    assert not proposal['error']
    assert proposal['initialization']
    assert set(proposal['process_change']['files']) == set(missing)
    evidence = server.context['initialization']
    assert evidence['missing_files'] == list(missing)
    assert evidence['documents']['README.md']['sha'] == head
    assert './scripts/check --ci' in str(evidence['documents']['package.json'])
    assert 'NEVER_SEND_THIS_SECRET' not in str(evidence)
    assert core.git(repo, 'rev-parse', 'HEAD') == head
    assert not (repo / 'executed-during-setup').exists()
    for name in missing:
        assert not (repo / name).exists()
    coach.apply(session['id'], proposal['id'])
    assert set(core.git(repo, 'diff', '--name-only', head, 'HEAD').splitlines()) == set(missing)
    assert factory_config.read('alpha')['initialized']
    assert actions.factory_view(core.get('factories', 'alpha'))['process_setup']['missing_files'] == []
    for name, content in existing.items():
        assert (repo / name).read_bytes() == content
    with pytest.raises(ValueError, match='missing process files'):
        coach.discuss('Initialize again', factory_id='alpha', initialize=True)


def test_initialization_can_ask_for_missing_command_and_continue_after_answer(connected):
    server, root = connected
    for name in ('factory.yaml', 'factory-interface.yaml'):
        (root / 'alpha' / name).unlink()
    head = commit(root / 'alpha')
    store.invalidate()
    server.proposal = {'reply': 'Which command checks this project?', 'configuration': None}
    session = coach.discuss('Initialize', factory_id='alpha', initialize=True)
    assert session['initialization'] and session['proposal'] is None
    assert core.git(root / 'alpha', 'rev-parse', 'HEAD') == head
    server.proposal = {'reply': 'Command taken from your answer.', 'patch': {'interface_additions': {'actions': {'checks.test': {'argv': ['./check']}}}}}
    continued = coach.discuss('Use ./check', factory_id='alpha', session_id=session['id'])
    assert continued['proposal']['initialization'] and not continued['proposal']['error']
    assert set(continued['proposal']['process_change']['files']) == {'factory.yaml', 'factory-interface.yaml'}


def test_initialization_cannot_modify_an_existing_process_file(connected):
    server, root = connected
    interface = root / 'alpha/factory-interface.yaml'
    interface.unlink()
    head = commit(root / 'alpha')
    store.invalidate()
    server.proposal = {'reply': 'Setup plus unannounced process change.', 'patch': {
        'limits': {'rework': 1}, 'interface_additions': {'actions': {'checks.test': {'argv': ['python3', '-V']}}}}}
    session = coach.discuss('Initialize', factory_id='alpha', initialize=True)
    assert 'Existing files stay unchanged' in session['proposal']['error']
    with pytest.raises(ValueError):
        coach.apply(session['id'], session['proposal']['id'])
    assert core.git(root / 'alpha', 'rev-parse', 'HEAD') == head
    assert not interface.exists()


def test_missing_digest_cannot_bypass_preview(connected):
    from windmill_factory.errors import ActionError

    _, root = connected
    current = factory_config.read("alpha")
    flow = factory_config.parse(current["content"])
    flow["limits"]["rework"] = 2
    req = actions.FactoryEdit(
        content=process_files.dump(flow), revision=current["revision"], preview=True
    )
    assert actions.edit_factory_config(req, "alpha")
    flow["limits"]["rework"] = 1
    req.content = process_files.dump(flow)
    req.preview = False
    with pytest.raises(ActionError) as error:
        actions.edit_factory_config(req, "alpha")
    assert error.value.status_code == 409
    assert (
        factory_config.parse((root / "alpha/factory.yaml").read_text())["workflows"][
            "feature"
        ]["limits"]["rework"]
        == 3
    )


@pytest.mark.parametrize("source", ["factory", "global", "portfolio"])
def test_publish_opt_out_requires_explicit_git_migration(connected, source):
    _, root = connected
    old = core.get("factories", "alpha")
    cfg = factory_config.parse(old["config"])
    cfg["publish"].update(mode="local", automatic=False)
    if source == "portfolio":
        raw = "version: 1\nextends: hub\nworkflows: {feature: {publish: {automatic: false}}}"
        core.put("settings", "portfolio_workflow", {"content": raw})
    elif source == "global":
        core.put("settings", "factory_configuration", {"content": process_files.dump(cfg)})
        old["config"] = None
    else:
        old["config"] = process_files.dump(cfg)
    core.put("factories", "alpha", old)
    core.put("settings", "windmill", {"configured": True})
    current = factory_config.read("alpha")
    assert not current["initialized"] and "automatic" in current["publication_migration"]
    with pytest.raises(ValueError, match="workflows.feature.publish"):
        core.start_run("alpha", "Check publication migration", "alpha")

    # A reviewed Git choice unblocks the project without deleting historical settings.
    req = actions.FactoryEdit(content=process_files.dump(cfg), revision=current["revision"], preview=True)
    req.process_digest = actions.edit_factory_config(req, "alpha")["process_change"]["digest"]
    req.preview = False
    saved = actions.edit_factory_config(req, "alpha")
    assert saved["initialized"] and not saved["publication_migration"]
    document = factory_config.parse((root / "alpha/factory.yaml").read_text())
    assert document["workflows"]["feature"]["publish"]["mode"] == "local"


def apply_preview(current, **changes):
    request = actions.FactoryEdit(revision=current['revision'], process_scope='startup', preview=True, **changes)
    preview = actions.edit_factory_config(request, 'alpha')
    request.process_digest = preview['process_change']['digest']
    request.preview = False
    actions.edit_factory_config(request, 'alpha')
    return factory_config.read('alpha')


def test_named_delivery_and_integration_survive_git_editor(connected):
    from pathlib import Path
    from test_named_workflows import HUB

    current = factory_config.read('alpha')
    content = current['content'] + '\n' + HUB + Path(__file__).with_name('compact.yaml').read_text()
    saved = apply_preview(current, content=content)
    flow = factory_config.parse(saved['content'])
    assert flow['integration_workflow']['approval'] == 'source_approvals'
    assert set(flow['routing']['workflows']) == {'changes', 'release'}
    assert flow['routing']['workflows']['release']['stations']['compare']['next']['conflict'] == 'combine'


def test_switch_line_with_customized_builder(connected):
    from windmill_factory.feature_layout import DEFAULTS

    options = dict(DEFAULTS, plan_review=False, split_build=True, second_review=True)

    split = apply_preview(factory_config.read('alpha'), line=options, rework=1)
    flow = factory_config.parse(split['content'])
    flow['stations']['frontend']['instructions'] = 'Check keyboard navigation'
    edited = apply_preview(split, content=yaml.safe_dump(flow))
    saved = apply_preview(edited, line=DEFAULTS, rework=1)
    assert 'frontend' not in factory_config.parse(saved['content'])['stations']
    restored = apply_preview(saved, line=options, rework=1)
    assert factory_config.parse(restored['content'])['stations']['frontend']['instructions'] == 'Check keyboard navigation'


def test_remove_last_station_override():
    raw = "version: 1\nextends: hub\nworkflows: {feature: {stations: {review: {instructions: Extra}}}}"
    defaults = factory_config.parse(core.CONFIG_PATH.read_text())
    before = contracts.overlay(raw, defaults)
    after = contracts.overlay(None, defaults)
    updated = process_files.patch_document(raw, before, after)
    assert (
        contracts.overlay(updated, defaults)["stations"]["review"]
        == after["stations"]["review"]
    )


def test_designer_reads_local_views_then_updates_only_changed_projects(connected, monkeypatch):
    from windmill_factory import factory_views

    _, root = connected
    active = [core.get("factories", key) for key in ("alpha", "beta")]
    rendered = []

    def render(factory, link, **kwargs):
        rendered.append(factory["id"])
        return actions.factory_view(factory, link, **kwargs)

    def views(initial=False):
        store.invalidate()
        return factory_views.views(active, {}, render, initial=initial)

    def offline(*args, **kwargs):
        pytest.fail("The initial display must not contact the remote")

    with monkeypatch.context() as patch:
        patch.setattr(factory_views, "remote_head", offline)
        patch.setattr(process_files, "snapshot", offline)
        original = views(initial=True)
    assert rendered == ["alpha", "beta"]
    rendered.clear()
    assert views() == original and not rendered
    source = root / "alpha"
    path = source / "factory.yaml"
    path.write_text(path.read_text().replace("rework: 3", "rework: 2"))
    commit(source)
    assert views(initial=True) == original and not rendered
    updated = views()
    assert rendered == ["alpha"] and updated[1] == original[1]
    assert updated[0]["configuration"]["limits"]["rework"] == 2
    assert views(initial=True) == updated
    (source / "README.md").write_text("New commit without a process change")
    commit(source)
    assert views()[0]["process_revision"] != updated[0]["process_revision"]
    with monkeypatch.context() as patch:
        patch.setattr(factory_views, "remote_head", lambda project: None)
        assert "Git is unreachable" in views()[0]["contract_error"]
    assert not views()[0]["contract_error"]


def test_package_picker_saves_only_reviewed_station_capabilities(connected):
    # GIVEN a Git-backed startup with a package and a named project action.
    _, root = connected
    repo = root / 'alpha'
    package = repo / 'harness' / 'audit'
    package.mkdir(parents=True)
    (package / 'SKILL.md').write_text('Read the checklist.')
    (package / 'checklist.md').write_text('Check the empty state.')
    file = repo / 'factory-interface.yaml'
    interface = yaml.safe_load(file.read_text())
    interface['resources'] = {'skills.audit': {'path': 'harness/audit'}}
    file.write_text(yaml.safe_dump(interface))
    commit(repo)
    store.invalidate()
    current = actions.read_factory_config('alpha', 'review')
    assert current['harness']['packages']['skills.audit']['tree']
    # WHEN an owner previews and approves the selection THEN only this startup changes.
    selection = {'available_skills': ['skills.audit'], 'tools': ['checks.test']}
    request = actions.FactoryEdit(revision=current['revision'], stage='review', selection=selection, preview=True)
    preview = actions.edit_factory_config(request, 'alpha')
    request.process_digest = preview['process_change']['digest']
    request.preview = False
    actions.edit_factory_config(request, 'alpha')
    actual = actions.read_factory_config('alpha', 'review')['effective']['stations']['review']
    assert all(actual[key] == ids for key, ids in selection.items())
    assert 'skills.audit' not in (root / 'beta/factory.yaml').read_text()


def test_sandbox_changes_require_git_approval_and_can_be_removed(connected):
    _, root = connected
    project = root / 'alpha/factory.yaml'
    for settings in (dict(enabled=True, network=dict(mode="disabled")), {}):
        current = factory_config.read("alpha")
        before = project.read_bytes() if project.exists() else None
        request = actions.FactoryEdit(revision=current["revision"], stage="review", sandbox=settings, preview=True)
        preview = actions.edit_factory_config(request, "alpha")
        assert "sandbox" in preview["process_change"]["diff"]
        assert (project.read_bytes() if project.exists() else None) == before
        request.process_digest = preview["process_change"]["digest"]
        request.preview = False
        actions.edit_factory_config(request, "alpha")
        flow = factory_config.parse(factory_config.read("alpha")["content"])
        assert flow["stations"]["review"].get("sandbox", {}) == settings
