#!/usr/bin/env python3
"""Interactive maintenance of installed components, with explicit coverage limits.

Only stdlib modules load into this process. Before package changes all later
helpers, manifests and recipes come from one frozen, root-owned runtime bundle.
The public bundle contains only shipped runtime resources; journals and source
staging live separately with private permissions.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import uuid

BUNDLE = Path(__file__).resolve().parents[2]
BAD = {'conflict', 'unsupported', 'unknown', 'failed'}
LIMITS = [
    'Official packages: one ordinary interactive pacman -Syu; repository targets are resolved there.',
    'Chrome: authenticated Google stable metadata, pinned signing key, freshness and SHA256 checks.',
    'Aska CLI: install a newer trusted CLI artifact manually; no signed Aska repository or release service exists.',
    'Lucid: only the reviewed target in this CLI bundle; install a newer trusted CLI for a newer reviewed target.',
    'Other foreign/local packages have no Aska update provider.',
]
# Keep this aligned with package-cli.py's runtime layout, not the checkout tree.
FIXED = ('VERSION', 'setup.sh', 'scripts/setup-security.sh',
         'scripts/install-google-chrome.sh', 'scripts/install-lucid.sh',
         'packages/google-chrome/PKGBUILD.in', 'packages/lucid/PKGBUILD',
         'packages/lucid/release.json')
GLOBS = (('scripts/lib', '*.py'), ('scripts/lib', '*.sh'), ('scripts/modules', '*.sh'),
         ('scripts/session', '*'), ('presets', '*.preset'), ('packages', '*.txt'),
         ('packages/presets', '*.txt'), ('config', '**/*'))


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def secure_path(path, *, owner=0):
    """Check every existing parent, including a dangling final symlink."""
    for item in [path, *path.parents]:
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if info.st_uid != owner or info.st_mode & 0o022 or stat.S_ISLNK(info.st_mode):
            raise ValueError(f'Unsafe owner, writable path or symlink: {item}')
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            raise ValueError(f'Unsafe path type: {item}')


def private_directory(path):
    secure_path(path)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)


def atomic_json(path, data):
    fd, temporary = tempfile.mkstemp(prefix='.update-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(temporary).unlink(missing_ok=True)


def freeze_bundle(source, destination):
    """Materialize only the three documented package layout links.

    No traversal of .local, Git, user homes, arbitrary links or unlisted roots.
    Applying a checkout requires making/installing a trusted root-owned bundle.
    """
    secure_path(source)
    for name in ('config', 'packages', 'presets'):
        link = source / name
        if link.is_symlink():
            if os.readlink(link) != '../../share/aska/cli/' + name:
                raise ValueError(f'Unexpected package resource link: {link}')
            secure_path(link.resolve(strict=True))
    inventory = set(FIXED)
    for directory, pattern in GLOBS:
        inventory.update(str(p.relative_to(source)) for p in (source / directory).glob(pattern)
                         if not p.is_dir() or p.is_symlink())
    hashes = {}
    for relative in sorted(inventory):
        original = source / relative
        # Only the top package links above may resolve outside the code root.
        parts = Path(relative).parts
        base = (source / parts[0]).resolve() if parts[0] in ('config', 'packages', 'presets') else source
        candidate = base.joinpath(*parts[1:]) if parts[0] in ('config', 'packages', 'presets') else original
        secure_path(candidate)
        if not candidate.is_file():
            raise ValueError(f'Missing runtime file: {relative}')
        content = candidate.read_bytes()
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        target.write_bytes(content)
        target.chmod(0o755 if relative.endswith('.sh') or relative.startswith('scripts/session/') else 0o644)
        hashes[relative] = hashlib.sha256(content).hexdigest()
    for directory in [destination, *(p for p in destination.rglob('*') if p.is_dir())]:
        directory.chmod(0o755)
    (destination / 'FROZEN.json').write_text(json.dumps(hashes, sort_keys=True) + '\n')
    (destination / 'FROZEN.json').chmod(0o644)
    return hashes


class Updater:
    def __init__(self, bundle=BUNDLE, root=Path('/')):
        self.bundle, self.root = Path(bundle), Path(root)
        self.state = self.root / 'var/lib/aska'
        self.cache = self.root / 'var/cache/aska'
        self.record = None
        self.record_path = None
        self.lock_fd = None

    def run(self, arguments, *, interactive=False):
        env = {'PATH': '/usr/bin', 'LC_ALL': 'C', 'HOME': '/root' if os.geteuid() == 0 else pwd.getpwuid(os.geteuid()).pw_dir}
        if 'TERM' in os.environ:
            env['TERM'] = os.environ['TERM']
        return subprocess.run([str(arg) for arg in arguments], text=True,
                              capture_output=not interactive, env=env, cwd='/',
                              pass_fds=(self.lock_fd,) if self.lock_fd is not None else ())

    def checked(self, arguments, *, interactive=False):
        result = self.run(arguments, interactive=interactive)
        if result.returncode:
            raise ValueError(f'{Path(arguments[0]).name} failed ({result.returncode}): ' +
                             ((result.stderr or result.stdout or '').strip()[-3000:]))
        return result.stdout

    def helper(self, name, *arguments, account=None):
        command = ['/usr/bin/python', '-I', '-B', self.bundle / 'scripts/lib' / name, *arguments]
        if account is not None:
            command += ['--home', account.pw_dir, '--uid', str(account.pw_uid), '--bundle', self.bundle]
            if os.geteuid() != account.pw_uid:
                command = ['/usr/bin/runuser', '-u', account.pw_name, '--', '/usr/bin/env', '-i',
                           'HOME=' + account.pw_dir, 'PATH=/usr/bin', 'LC_ALL=C', *command]
        result = self.run(command)
        try:
            data = json.loads(result.stdout)
        except (json.JSONDecodeError, TypeError) as error:
            raise ValueError(f'{name} returned no valid result: {(result.stderr or "")[-3000:]}') from error
        if not isinstance(data, dict):
            raise ValueError(f'{name} returned an invalid result')
        if result.returncode and data.get('state') not in BAD:
            raise ValueError(f'{name} failed: {(result.stderr or str(data))[-3000:]}')
        return data

    def packages(self):
        output = self.checked(['/usr/bin/pacman', '-Q'])
        return dict(line.split(' ', 1) for line in output.splitlines() if line)

    def foreign(self):
        result = self.run(['/usr/bin/pacman', '-Qm'])
        if result.returncode not in (0, 1) or (result.returncode and result.stderr):
            raise ValueError('Unable to discover foreign/local packages: ' + (result.stderr or ''))
        return dict(line.split(' ', 1) for line in result.stdout.splitlines() if line)

    def compare(self, installed, target):
        value = self.checked(['/usr/bin/vercmp', installed, target]).strip()
        if value not in ('-1', '0', '1'):
            raise ValueError('Unexpected pacman version comparison result')
        return int(value)

    def pacman_lock(self):
        database = self.checked(['/usr/bin/pacman-conf', 'DBPath']).strip()
        if not database.startswith('/') or '\n' in database:
            raise ValueError('Cannot determine pacman database path')
        return self.root / database.lstrip('/') / 'db.lck'

    def guards(self):
        blockers = []
        try:
            # Traversal may be denied to an ordinary user's read-only plan.
            list(self.state.iterdir()) if self.state.exists() else None
            for name in ('pending', 'confirming'):
                if os.path.lexists(self.state / name):
                    blockers.append(f'Unfinished setup {name}: finish its confirmation/recovery before updating')
            operation = self.state / 'lock'
            if self.lock_fd is None and os.path.lexists(operation):
                fd = os.open(operation, os.O_RDONLY | os.O_NOFOLLOW)
                try:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        blockers.append('Another Aska operation is running')
                finally:
                    os.close(fd)
        except PermissionError:
            blockers.append('Unknown: private setup/operation state requires a root apply preflight')
        lock = self.pacman_lock()
        if os.path.lexists(lock):
            blockers.append(f'Pacman database lock exists: {lock}; wait for/reconcile the owning operation, never delete it here')
        return blockers

    @contextmanager
    def operation_lock(self):
        # Setup and all saved setup rollback scripts flock this exact inode.
        private_directory(self.state)
        lock = self.state / 'lock'
        secure_path(lock)
        fd = os.open(lock, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError('Another Aska operation is running') from error
            # Keep the lock through a child still finishing after parent death.
            self.lock_fd = fd
            blockers = self.guards()
            if blockers:
                raise ValueError('; '.join(blockers))
            yield
        finally:
            self.lock_fd = None
            os.close(fd)

    def accounts(self):
        # Include regular login accounts even when their homes are inaccessible
        # to the caller; unknown is honest and root apply checks them as users.
        return [entry for entry in pwd.getpwall() if entry.pw_uid >= 1000 and entry.pw_uid != 65534
                and entry.pw_dir.startswith('/') and Path(entry.pw_dir) != Path('/')]

    def profiles(self):
        results = []
        for account in self.accounts():
            item = {'user': account.pw_name, 'uid': account.pw_uid, 'home': account.pw_dir}
            if os.geteuid() not in (0, account.pw_uid):
                item.update(state='unknown', reason='Inspection requires this account or root apply')
            elif not Path(account.pw_dir).exists():
                item.update(state='absent', reason='Account home does not exist')
            else:
                try:
                    item.update(self.helper('lucid_profile.py', 'inspect', account=account))
                except (ValueError, OSError) as error:
                    item.update(state='failed', reason=str(error))
            results.append(item)
        return results

    def chrome_compatibility(self):
        result = {'state': 'compatible', 'provenance': 'No Aska Google verification receipt; compatible non-Aska package'}
        try:
            details = self.checked(['/usr/bin/pacman', '-Qi', 'google-chrome'])
            if not any(line.split(':', 1)[0].strip() == 'Architecture' and line.split(':', 1)[1].strip() == 'x86_64'
                       for line in details.splitlines() if ':' in line):
                raise ValueError('Chrome package architecture must be x86_64')
            files = set(self.checked(['/usr/bin/pacman', '-Qlq', 'google-chrome']).splitlines())
            required = {'/opt/google/chrome/chrome', '/opt/google/chrome/google-chrome',
                        '/usr/share/applications/google-chrome.desktop'}
            if not required <= files or not files & {'/usr/bin/google-chrome', '/usr/bin/google-chrome-stable'}:
                raise ValueError('Unsupported google-chrome package layout')
            for path in required:
                actual = self.root / path.lstrip('/')
                secure_path(actual)
                if not actual.is_file():
                    raise ValueError('Missing Chrome package file: ' + path)
            receipt = self.root / 'usr/share/doc/google-chrome/aska-source.json'
            if receipt.exists() or receipt.is_symlink():
                secure_path(receipt)
                marker = json.loads(receipt.read_text())
                result['provenance'] = 'Recorded Aska Google receipt (historical metadata is not reauthenticated)'
                result['receipt'] = marker
        except (OSError, ValueError, KeyError) as error:
            result.update(state='unsupported', reason=str(error))
        return result

    def discover(self):
        packages = self.packages()
        target = self.helper('lucid_release.py', 'show', '--bundle', self.bundle)
        result = dict(schema=1, mode='plan', cli_bundle=(self.bundle / 'VERSION').read_text().strip(),
                      packages=packages, limits=LIMITS, blockers=self.guards(),
                      official={'state': 'not_checked', 'target': 'Resolved by interactive full pacman -Syu; no database refresh in plan'},
                      foreign_without_provider={name: version for name, version in self.foreign().items()
                                                if name not in ('google-chrome', 'aska-lucid', 'aska-cli')},
                      chrome={'installed': packages.get('google-chrome'), 'target': None,
                              'state': 'not_checked' if 'google-chrome' in packages else 'absent',
                              'target_lookup': 'Not fetched by plan; root preflight authenticates Google metadata'},
                      lucid={'installed': packages.get('aska-lucid'), 'target': target,
                             'state': 'absent'}, profiles=[])
        if 'google-chrome' in packages:
            result['chrome']['compatibility'] = self.chrome_compatibility()
            if result['chrome']['compatibility']['state'] in BAD:
                result['blockers'].append('Chrome package compatibility: ' + result['chrome']['compatibility']['reason'])
        if 'aska-lucid' in packages:
            relation = self.compare(packages['aska-lucid'], target['package_version'])
            result['lucid']['state'] = 'newer_than_bundle' if relation > 0 else 'current' if relation == 0 else 'eligible'
            if relation > 0:
                result['blockers'].append('Installed Lucid is newer than this reviewed bundle; install a matching/newer trusted CLI')
            result['profiles'] = self.profiles()
            if relation < 0:
                try:
                    result['lucid']['compatibility'] = self.lucid_compatibility(packages['aska-lucid'])
                except (OSError, ValueError) as error:
                    result['blockers'].append('Installed Lucid origin/integrity: ' + str(error))
            if relation == 0:
                try:
                    self.validate_runtime()
                except (OSError, ValueError) as error:
                    result['blockers'].append('Installed Lucid runtime integrity: ' + str(error))
        result['helpers'] = self.helper('managed_copies.py', 'inspect', '--bundle', self.bundle)
        if result['helpers']['state'] in BAD:
            result['blockers'].append('Managed system helper conflicts; inspect the per-path evidence')
        for profile in result['profiles']:
            if profile['state'] in BAD:
                result['blockers'].append(f"Lucid user {profile['user']}: {profile['state']}; {profile.get('reason', 'inspect conflict evidence')}")
        return result

    def lucid_compatibility(self, installed):
        runtime = self.root / 'usr/share/aska/lucid'
        secure_path(runtime)
        # Reuse C1's admission/hash checks for a legacy packaged runtime. Its
        # source files, including normally mutable profile seeds, are immutable
        # inside /usr/share. No profile method is applied and no code executes.
        code = """
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "scripts/lib"))
from lucid_profile import Profile
profile = Profile(Path("/"), 0, Path(sys.argv[2]), Path(sys.argv[1]))
commit = (profile.runtime / "ASKA_COMMIT").read_text().strip()
if commit not in profile.catalog["releases"]:
    raise ValueError("Unreviewed packaged Lucid origin: " + commit)
baseline = profile.catalog["releases"][commit]
issues = profile.candidate_conflicts(profile.runtime, baseline) + profile.conflicts(profile.runtime, baseline, mutable=False)
if issues:
    raise ValueError("Packaged Lucid source conflicts: " + json.dumps(issues))
print(json.dumps(dict(state="compatible", commit=commit, version=baseline["version"])))
"""
        result = json.loads(self.checked(['/usr/bin/python', '-I', '-B', '-c', code, self.bundle, runtime]))
        if self.compare(installed.rsplit('-', 1)[0], result['version']) != 0:
            raise ValueError('Installed Lucid package version and reviewed origin differ')
        return result

    def validate_runtime(self):
        # Reuse C1's exact packaged-source validator, not profile operations.
        # Its constructor only loads trusted bundle metadata; these constant
        # home/UID values are unused by validate_runtime (no user paths touched).
        code = ('import sys; from pathlib import Path; '
                'sys.path.insert(0, str(Path(sys.argv[1]) / "scripts/lib")); '
                'from lucid_profile import Profile; '
                'Profile(Path("/"), -1, Path(sys.argv[2]), Path(sys.argv[1])).validate_runtime()')
        runtime = self.root / 'usr/share/aska/lucid'
        secure_path(runtime)
        self.checked(['/usr/bin/python', '-I', '-B', '-c', code, self.bundle, runtime])

    def save(self):
        self.record['updated'] = now()
        atomic_json(self.record_path, self.record)
        atomic_json(self.record_path.parent / 'latest.json', self.record)

    def step(self, name, operation):
        self.record['phase'] = name
        self.record['steps'][name] = {'state': 'running', 'started': now()}
        self.save()
        try:
            result = operation()
            state = 'deferred' if name == 'profiles' and any(item['state'] == 'deferred_active' for item in result) else 'complete'
            self.record['steps'][name].update(state=state, result=result, finished=now())
            self.save()
            return result
        except BaseException as error:
            self.record['steps'][name].update(state='failed', reason=str(error) or type(error).__name__, finished=now())
            self.save()
            raise

    def available(self, path, required):
        free = shutil.disk_usage(path).free
        if free < required:
            raise ValueError(f'Insufficient free space at {path}: need {required} bytes, available {free}')
        return {'path': str(path), 'required_bytes': required, 'available_bytes': free}

    def preflight(self, sources):
        plan = self.discover()
        self.record['discovery'] = plan
        self.save()
        if plan['blockers']:
            show_plan(plan)
            raise ValueError('; '.join(plan['blockers']))
        if plan['chrome']['installed']:
            chrome = sources / 'chrome'
            metadata = self.helper('chrome_download.py', chrome, '--metadata-only')
            plan['chrome']['target'] = metadata
            plan['chrome']['source_directory'] = str(chrome)
            relation = self.compare(plan['chrome']['installed'], metadata['package_version'])
            plan['chrome']['state'] = 'newer' if relation > 0 else 'current' if relation == 0 else 'eligible'
        # Aggregate concurrent staging/backup requirements by filesystem, so
        # several user homes sharing one partition cannot each claim its space.
        # Pacman retains responsibility for the full system transaction itself.
        chrome_needed = plan['chrome']['state'] == 'eligible'
        lucid_needed = plan['lucid']['state'] == 'eligible'
        gib = 1024**3
        allocations = [(sources, (chrome_needed + 2 * lucid_needed) * gib + 128 * 1024**2),
                       (self.root / 'var/tmp', (2 * chrome_needed + 3 * lucid_needed) * gib),
                       (self.root / 'usr', chrome_needed * gib + lucid_needed * 256 * 1024**2)]
        allocations.extend((Path(profile['home']), profile.get('required_bytes', 0))
                           for profile in plan['profiles']
                           if profile['state'] in {'eligible', 'deferred_active'})
        devices = {}
        for path, required in allocations:
            # Absent/current profiles do no staging. Zero-byte requirements
            # must not turn a missing, unused path into a maintenance blocker.
            if required <= 0:
                continue
            device = path.stat().st_dev
            entry = devices.setdefault(device, {'path': path, 'required': 0, 'allocations': []})
            entry['required'] += required
            entry['allocations'].append({'path': str(path), 'bytes': required})
        plan['resources'] = [dict(self.available(entry['path'], entry['required']), allocations=entry['allocations'])
                             for entry in devices.values()]
        if chrome_needed:
            self.helper('chrome_download.py', sources / 'chrome', '--payload')
        if plan['lucid']['state'] == 'eligible':
            target = plan['lucid']['target']
            archive = self.cache / 'update-sources' / (target['archive_sha256'] + '.tar.gz')
            secure_path(archive)
            if not archive.exists():
                partial = sources / 'lucid.tar.gz.partial'
                self.checked(['/usr/bin/curl', '--fail', '--silent', '--show-error', '--location',
                              '--proto', '=https', '--proto-redir', '=https', '--connect-timeout', '30',
                              '--max-time', '1800', '--output', partial, target['source_url']])
                if digest(partial) != target['archive_sha256']:
                    raise ValueError('Lucid source archive differs from reviewed SHA256')
                partial.replace(archive)
            if digest(archive) != target['archive_sha256']:
                raise ValueError(f'Cached Lucid source differs from reviewed SHA256: {archive}')
            plan['lucid']['source_archive'] = str(archive)
        self.record['discovery'] = plan
        self.save()
        return plan

    def install_provider(self, name, plan):
        package = 'google-chrome' if name == 'chrome' else 'aska-lucid'
        installed = self.packages().get(package)
        if not plan[name]['installed'] or not installed:
            return dict(state='absent', reason='Not installed; no optional installation', installed=installed)
        target = plan[name]['target']['package_version']
        relation = self.compare(installed, target)
        if name == 'lucid' and relation > 0:
            raise ValueError('Lucid advanced beyond this frozen reviewed target; rerun from a matching/newer trusted CLI before activating profiles')
        if relation >= 0:
            return dict(state='newer' if relation > 0 else 'current', installed=installed, target=target)
        blockers = self.guards()
        if blockers:
            raise ValueError('; '.join(blockers))
        if name == 'chrome':
            compatibility = self.chrome_compatibility()
            if compatibility['state'] in BAD:
                raise ValueError(compatibility['reason'])
            arguments = ['--verified-source', plan[name]['source_directory']]
            script = 'install-google-chrome.sh'
        else:
            arguments = ['--source-archive', plan[name]['source_archive']]
            script = 'install-lucid.sh'
        self.checked(['/bin/bash', self.bundle / 'scripts' / script, '--after-system-upgrade', *arguments], interactive=True)
        actual = self.packages().get(package)
        if actual != target:
            raise ValueError(f'{package} installation did not reach {target}; actual {actual}')
        return dict(state='installed', installed=actual, target=target)

    def refresh_helpers(self):
        result = self.helper('managed_copies.py', 'apply', '--bundle', self.bundle)
        if result['state'] in BAD:
            # A helper failure may follow earlier successful replacements.
            self.record['helper_failure'] = result
            self.record['helpers_after_failure'] = self.helper('managed_copies.py', 'inspect', '--bundle', self.bundle)
            self.save()
            raise ValueError('Managed helper refresh failed: ' + json.dumps(result))
        return result

    def activate_profiles(self, plan):
        if not plan['lucid']['installed'] or 'aska-lucid' not in self.packages():
            return []
        accounts = {entry.pw_uid: entry for entry in self.accounts()}
        results = []
        self.record['profile_results'] = results
        for profile in plan['profiles']:
            if profile['state'] == 'absent':
                results.append(profile)
            else:
                account = accounts.get(profile['uid'])
                if not account or account.pw_dir != profile['home'] or account.pw_name != profile['user']:
                    result = dict(state='failed', reason='Account changed since preflight')
                else:
                    try:
                        result = self.helper('lucid_profile.py', 'apply', account=account)
                    except (OSError, ValueError) as error:
                        result = dict(state='failed', reason=str(error))
                results.append(dict(profile, **result))
            self.save()
        if any(result['state'] in BAD for result in results):
            raise ValueError('Some Lucid profiles failed; see per-user results and recover after resolving the named conflict')
        return results

    def apply(self):
        with self.operation_lock():
            identity = uuid.uuid4().hex
            private_directory(self.state / 'updates')
            self.record_path = self.state / 'updates' / (identity + '.json')
            previous = self.record_path.parent / 'latest.json'
            secure_path(previous)
            prior = json.loads(previous.read_text()) if previous.exists() else None
            if prior is not None and not isinstance(prior, dict):
                raise ValueError('Invalid previous update result; retain it for review: ' + str(previous))
            self.record = dict(schema=1, id=identity, started=now(), state='running', phase='freeze',
                               previous={'id': prior.get('id'), 'state': prior.get('state'), 'phase': prior.get('phase')} if prior else None,
                               limits=LIMITS, steps={name: {'state': 'not_attempted'} for name in
                                                   ('freeze', 'preflight', 'system', 'chrome', 'lucid', 'helpers', 'profiles')})
            self.save()
            try:
                # Public trusted runtime and private data have separate roots.
                secure_path(self.cache)
                self.cache.mkdir(mode=0o755, parents=True, exist_ok=True)
                self.cache.chmod(0o755)
                public = self.cache / 'update-bundles'
                secure_path(public)
                public.mkdir(mode=0o755, exist_ok=True)
                public.chmod(0o755)
                destination = public / identity
                self.step('freeze', lambda: freeze_bundle(self.bundle, destination))
                self.bundle = destination
                self.record['bundle'] = str(destination)
                self.record['cli_bundle'] = (destination / 'VERSION').read_text().strip()
                private_directory(self.cache / 'update-sources')
                sources = self.cache / 'update-sources' / identity
                private_directory(sources)
                print('Checking installed components, profiles, sources and space before package changes...', flush=True)
                plan = self.step('preflight', lambda: self.preflight(sources))
                show_plan(plan)
                print('\nPreflight passed. Pacman will request ordinary confirmation for the full system upgrade.', flush=True)
                dependencies = ['base-devel'] if any(plan[name]['state'] == 'eligible' for name in ('chrome', 'lucid')) else []
                if plan['chrome']['state'] == 'eligible':
                    # Existing Chrome may come from another compatible recipe.
                    dependencies += [line for line in (self.bundle / 'packages/google-chrome.txt').read_text().splitlines()
                                     if line and not line.startswith('#')]
                dependencies = list(dict.fromkeys(dependencies))
                def system_upgrade():
                    blockers = self.guards()
                    if blockers:
                        raise ValueError('; '.join(blockers))
                    self.checked(['/usr/bin/pacman', '-Syu', *(['--needed', *dependencies] if dependencies else [])], interactive=True)
                    return {'state': 'complete'}
                self.step('system', system_upgrade)
                self.step('chrome', lambda: self.install_provider('chrome', plan))
                self.step('lucid', lambda: self.install_provider('lucid', plan))
                self.step('helpers', self.refresh_helpers)
                results = self.step('profiles', lambda: self.activate_profiles(plan))
                self.record['state'] = 'deferred' if any(item['state'] == 'deferred_active' for item in results) else 'complete'
                self.record['phase'] = 'finished'
                self.record['packages_after'] = self.packages()
                self.record['guidance'] = ('Relaunch Chrome. Log out and back in to activate deferred Lucid profiles after affected applications stop. '
                                           'Reboot when required by system package changes; no reboot was forced. '
                                           'Setup rollback does not roll back package upgrades. This run used the frozen CLI ' + self.record['cli_bundle'] +
                                           '; rerun after a CLI package replacement to use its newer reviewed targets. '
                                           'Install a newer trusted CLI bundle manually for newer Aska/Lucid targets.')
                self.save()
                return 0
            except BaseException as error:
                self.record['state'] = 'interrupted' if isinstance(error, (KeyboardInterrupt, InterruptedError)) else 'failed'
                self.record['reason'] = str(error) or type(error).__name__
                try:
                    self.record['packages_after'] = self.packages()
                except (OSError, ValueError):
                    self.record['packages_after'] = 'unknown; inspect pacman before retry'
                self.record['guidance'] = ('Rerun sudo aska update after resolving the recorded failure; every run reinspects actual package/profile/helper state. '
                                           'Per-user journals recover forward with the matching trusted bundle; retain their private backups. '
                                           'No package rollback is provided.')
                self.save()
                return 1
            finally:
                if self.record:
                    show_result(self.record, self.record_path)


def show_plan(plan):
    print(f"Aska update plan — CLI bundle {plan['cli_bundle']}")
    print('Installed supported packages: ' + ', '.join(f'{name} {plan["packages"][name]}' for name in
          ('aska-cli', 'google-chrome', 'aska-lucid') if name in plan['packages']))
    print(f"Chrome: {plan['chrome']['state']}; target " + (str(plan['chrome']['target']['package_version']) if plan['chrome']['target'] else 'not checked'))
    if 'compatibility' in plan['chrome']:
        print('  ' + plan['chrome']['compatibility'].get('provenance', ''))
    print(f"Lucid: {plan['lucid']['state']}; reviewed target {plan['lucid']['target']['package_version']}")
    for profile in plan['profiles']:
        print(f"  User {profile['user']}: {profile['state']}")
        if profile.get('reason'):
            print('    ' + profile['reason'])
        for conflict in profile.get('conflicts', []):
            print('    ' + json.dumps(conflict, sort_keys=True))
    print('Managed helpers: ' + plan['helpers']['state'])
    for item in plan['helpers'].get('paths', []):
        if item['state'] != 'absent':
            print('  ' + item['path'] + ': ' + item['state'] + ('; ' + item['reason'] if 'reason' in item else ''))
    print('Foreign/local packages without a provider: ' +
          (', '.join(f'{name} {version}' for name, version in sorted(plan['foreign_without_provider'].items())) or 'none'))
    for limit in plan['limits']:
        print('Coverage: ' + limit)
    for blocker in plan['blockers']:
        print('Blocker/check: ' + blocker)
    if not plan['blockers']:
        print('Read-only discovery found no blockers. Apply still checks locks, sources, resource availability and per-user state.')


def show_result(record, path):
    print(f"\nAska update: {record['state']}. Result: {path}")
    for name, step in record['steps'].items():
        result = step.get('result')
        outcome = ('; ' + result['state']) if isinstance(result, dict) and result.get('state') else ''
        print(f"  {name}: {step['state']}" + outcome + ('; ' + step['reason'] if 'reason' in step else ''))
    packages = record.get('packages_after')
    if isinstance(packages, dict):
        for name in ('aska-cli', 'google-chrome', 'aska-lucid'):
            print(f"  Installed {name}: {packages.get(name, 'absent')}")
    for profile in record.get('profile_results', []):
        print(f"  Lucid {profile['user']}: {profile['state']}" + ('; ' + profile['reason'] if 'reason' in profile else ''))
        for name in ('backup', 'journal'):
            if profile.get(name):
                print(f"    {name}: {profile[name]}")
    if record.get('reason'):
        print('Error: ' + record['reason'], file=sys.stderr)
    if record.get('guidance'):
        print(record['guidance'])


def main():
    parser = argparse.ArgumentParser(description=__doc__, prog='aska update')
    parser.add_argument('--plan', action='store_true', help='read-only local discovery; Google/network targets are not fetched')
    parser.add_argument('--json', action='store_true', help='JSON plan (requires --plan)')
    args = parser.parse_args()
    if args.json and not args.plan:
        parser.error('--json requires --plan')
    updater = Updater()
    try:
        if args.plan:
            plan = updater.discover()
            print(json.dumps(plan, indent=2, sort_keys=True)) if args.json else show_plan(plan)
            return 0
        if os.geteuid() != 0:
            raise ValueError('Run sudo aska update to apply, or aska update --plan for read-only discovery')
        if not Path('/etc/arch-release').is_file() or os.uname().machine != 'x86_64':
            raise ValueError('Requires x86-64 Arch Linux')
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise ValueError('Run in a terminal to review package transactions')
        def interrupted(signum, frame):
            raise InterruptedError(f'Interrupted by signal {signum}')
        signal.signal(signal.SIGTERM, interrupted)
        return updater.apply()
    except (OSError, ValueError, KeyError) as error:
        print('Error: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
