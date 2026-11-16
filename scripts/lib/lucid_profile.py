#!/usr/bin/env python3
"""Inspect, seed and recover private Lucid profiles, always as their owner.

Trusted baselines come from the installed bundle, never from the user's marker.
The journal is a roll-forward transaction: runtime and copied executables are
staged before activation and every interrupted rename is repeatable. No personal
launcher is executed by this module.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

# -I keeps caller PYTHONPATH/site customizations out of installed execution.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lucid_release import BUNDLE, digest, release

SEEDS = {'prefs.json': 'lucidprefs/prefs.json', 'blur.json': 'lucidbar/blur.json',
         'clock_reminders.json': 'lucidbar/clock_reminders.json',
         'mpris_shazam.json': 'lucidbar/mpris_shazam.json', 'usage.json': 'luciddocks/usage.json',
         'wallpaper.json': 'luciddocks/wallpaper.json', 'moji-config.json': 'lucidmoji/config.json',
         'moji-state.json': 'lucidmoji/state.json', 'keys-state.json': 'lucidkeys/state.json',
         'widgets.json': 'lucidwidgets/widgets.json'}
DATA_COPIES = {'support/matugen/templates/quickshell-colors.json': '.config/matugen/templates/quickshell-colors.json',
               'support/cava/quickshell.conf': '.config/cava/quickshell.conf',
               'support/lucid/wallpaper-outputs.conf': '.config/lucid/wallpaper-outputs.conf',
               'support/lucid/themes/nord/quickshell.json': '.cache/quickshell/matugen.json'}
# Unmodified external data stays in place; these bounded application roots are
# additionally snapshotted. Arbitrary user-chosen wallpapers/output paths are
# deliberately never traversed or changed by migration.
BACKUP_DATA = ['.config/lucid', '.config/hypr', '.config/matugen', '.config/matugen-steam',
               '.config/cava', '.config/kitty', '.cache/current_theme', '.cache/current_mode',
               '.cache/current_wallpaper', '.cache/current_live_wallpaper',
               '.cache/quickshell', '.cache/lucid', '.local/state/lucid', '.local/share/lucid',
               '.local/share/applications/lucid.lumen.desktop',
               '.local/share/applications/lucid.lens.desktop',
               '.local/share/applications/lucid.clock.desktop']


def atomic_json(path, value):
    fd, name = tempfile.mkstemp(prefix='.aska-json-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
        sync_dir(path.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


PROC = Path('/proc')


def _process_identity(process):
    # comm may contain spaces and parentheses (notably "(sd-pam)").
    fields = (process / 'stat').read_text().rsplit(')', 1)[1].split()
    return dict(parent=int(fields[1]), group=int(fields[2]), session=int(fields[3]),
                flags=int(fields[6]), start=int(fields[19]))


def _user_manager(uid):
    """Anchor exceptions to the system manager, never to a user-chosen name."""
    try:
        result = subprocess.run(
            ['/usr/bin/systemctl', '--system', 'show', f'user@{uid}.service',
             '--property=MainPID,ControlGroup'],
            env={'PATH': '/usr/bin', 'LC_ALL': 'C'}, capture_output=True, text=True,
            check=True, timeout=2)
        properties = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
        pid = int(properties['MainPID'])
        group = properties['ControlGroup']
        if pid <= 1 or not group.startswith('/') or not group.endswith(f'/user@{uid}.service'):
            return None
        process = PROC / str(pid)
        identity = _process_identity(process)
        scope = f'0::{group}/init.scope'
        if (process.stat().st_uid != uid or identity['parent'] != 1
                or identity['group'] != pid or identity['session'] != pid
                or (process / 'comm').read_text().strip() != 'systemd'
                or (process / 'cmdline').read_bytes().split(b'\0')[:2] != [b'/usr/lib/systemd/systemd', b'--user']
                or (process / 'cgroup').read_text().strip() != scope):
            return None
        return dict(pid=pid, identity=identity, scope=scope)
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return None


def _manager_process(process, name, command, manager):
    if manager is None or name not in {'systemd', '(sd-pam)'}:
        return False
    try:
        identity = _process_identity(process)
        if int(process.name) == manager['pid']:
            return identity == manager['identity']
        # A service can spoof names and join its user's init.scope. The kernel's
        # PF_FORKNOEXEC bit proves this is still a fork of the anchored manager,
        # rather than an executed application. Parentage/group/session also match.
        # Linux include/linux/sched.h defines PF_FORKNOEXEC as 0x00000040.
        return (name == '(sd-pam)' and command.strip() == '(sd-pam)'
                and identity['parent'] == manager['pid'] and identity['flags'] & 0x40 != 0
                and identity['group'] == manager['pid'] and identity['session'] == manager['pid']
                and identity['start'] >= manager['identity']['start']
                and (process / 'cgroup').read_text().strip() == manager['scope']
                and _process_identity(PROC / str(manager['pid'])) == manager['identity'])
    except (OSError, ValueError, KeyError, IndexError):
        # Losing exemption evidence does not prove the inspected child exited.
        # Fall back to its normal cwd check, including conservative deferral.
        return False


def _process_exited(process):
    """Only a sole exited task or a vanished /proc entry proves irrelevance.

    ENOENT resolving cwd can mean an unlinked or namespace-only directory of a
    live process. A zombie leader can also have live sibling threads. Missing
    or unreadable task evidence is uncertainty, not proof the process exited.
    """
    try:
        state = (process / 'stat').read_text().rsplit(')', 1)[1].split()[0]
        if state not in {'Z', 'X', 'x'}:
            return False
        tasks = list((process / 'task').iterdir())
        if len(tasks) != 1 or tasks[0].name != process.name:
            return False
        # Prove the only task is still exited after enumerating siblings. More
        # than one task is conservatively live; the leader alone cannot speak
        # for the entire thread group after pthread_exit().
        state = (tasks[0] / 'stat').read_text().rsplit(')', 1)[1].split()[0]
        return state in {'Z', 'X', 'x'}
    except (OSError, ValueError, IndexError):
        try:
            process.stat()
        except FileNotFoundError:
            return True
        except OSError:
            pass
        return False


def active_processes(uid, home):
    """Defer for compositor, Quickshell, profile/support use or unknown access.

    The system user manager and its verified unexecuted PAM child are not Lucid
    sessions; their cwd/exe can be deliberately unreadable even to their UID.
    Every other uninspectable same-user process still defers activation.
    """
    found = []
    roots = [home / part for part in ['.config/quickshell', '.config/lucid',
                                      '.config/hypr/scripts/wallpaper']]
    manager = _user_manager(uid)
    for process in PROC.iterdir():
        if not process.name.isdigit():
            continue
        try:
            if process.stat().st_uid != uid or int(process.name) == os.getpid():
                continue
            if _process_exited(process):
                continue
            command = (process / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
            name = (process / 'comm').read_text().strip().lower()
            if (name in {'quickshell', 'qs', 'hyprland', 'start-hyprland'}
                    or any(str(root) in command for root in roots)):
                found.append({'pid': int(process.name), 'name': name})
                continue
            if _manager_process(process, name, command, manager):
                continue
            cwd = (process / 'cwd').resolve(strict=True)
            if any(cwd.is_relative_to(root) for root in roots):
                found.append({'pid': int(process.name), 'name': name})
        except (OSError, ValueError, IndexError):
            if not _process_exited(process):
                found.append({'pid': int(process.name), 'name': 'uninspectable'})
    return found


class Profile:
    def __init__(self, home, uid, runtime=Path('/usr/share/aska/lucid'), bundle=BUNDLE):
        self.home, self.uid, self.runtime, self.bundle = Path(home), uid, Path(runtime), Path(bundle)
        self.config = self.home / '.config'
        self.root = self.config / 'quickshell'
        self.state = self.config / '.aska-lucid-state'
        self.journal = self.state / 'journal.json'
        self.catalog = json.loads((self.bundle / 'config/update/lucid-baselines.json').read_text())
        self.target = release(self.bundle)

    def safe(self, path, recursive=False):
        """Reject ownership/symlink/type hazards before reading or copying data."""
        path = Path(path)
        if not path.is_absolute() or '..' in path.parts or not path.is_relative_to(self.home):
            raise ValueError(f'Unsafe profile path: {path}')
        current = self.home
        paths = [current]
        for part in path.relative_to(self.home).parts:
            current = current / part
            paths.append(current)
        for item in paths:
            if not item.exists() and not item.is_symlink():
                continue
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode) or info.st_uid != self.uid or not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
                raise ValueError(f'Unsafe ownership, type or symlink: {item}')
            if item != path and not stat.S_ISDIR(info.st_mode):
                raise ValueError(f'Non-directory profile parent: {item}')
            if item != self.home and info.st_mode & 0o022:
                raise ValueError(f'Group/other-writable profile path: {item}')
        # Ancestors outside HOME may be shared (/tmp in tests), but never symlinks.
        if any(p.is_symlink() for p in self.home.parents):
            raise ValueError(f'Symlinked home parent: {self.home}')
        if recursive and path.is_dir():
            for directory, dirs, files in os.walk(path, followlinks=False):
                for name in dirs + files:
                    self.safe(Path(directory) / name)

    def copies(self, baseline):
        return {name: '.config/lucid/' + Path(name).name for name in baseline['files']
                if name.startswith('support/lucid/') and len(Path(name).parts) == 3
                and Path(name).suffix in {'.sh', '.py'}} | {
                    'support/wallpaper/set-wallpaper.sh': '.config/hypr/scripts/wallpaper/set-wallpaper.sh'}

    def conflicts(self, root, baseline, mutable=True):
        issues = []
        for name, expected in baseline['files'].items():
            if mutable and name in self.catalog['mutable_paths']:
                continue
            path = root / name
            actual = digest(path) if path.is_file() else None
            if actual != expected:
                issues.append({'path': str(path), 'expected': expected, 'actual': actual})
        return issues

    @staticmethod
    def directories(files):
        return {str(parent) for name in files for parent in Path(name).parents if str(parent) != '.'}

    def candidate_conflicts(self, root, baseline, destination=None):
        """One complete admission policy for live, seeded and staged trees.

        Known source files retain their reviewed hashes. Additional data may be
        carried forward only if neither its name nor its type collides with the
        destination inventory; additional executable code is never adopted.
        """
        self.safe(root, True)
        issues = self.conflicts(root, baseline)
        files = set(baseline['files'])
        known = files | {'ASKA_COMMIT', 'ASKA_RUNTIME.json', 'ASKA_PROFILE.json'}
        directories = self.directories(files)
        target_files = set((destination or baseline)['files'])
        target_dirs = self.directories(target_files)
        mutable = set(self.catalog['mutable_paths'])
        for path in root.rglob('*'):
            name = str(path.relative_to(root))
            if path.is_dir():
                if name in known or name in mutable or name in target_files:
                    issues.append({'path': str(path), 'reason': 'Directory collides with a managed or mutable file'})
            elif path.is_file():
                if name in directories or (name not in files and name in target_dirs):
                    issues.append({'path': str(path), 'reason': 'Personal file collides with a runtime directory'})
                elif name not in known and name not in mutable:
                    if name in target_files or path.suffix in {'.qml', '.js', '.py', '.sh', '.so'} or path.stat().st_mode & 0o111:
                        issues.append({'path': str(path), 'reason': 'Unknown code or target path collision; retain and review'})
        return issues

    def support_conflicts(self, baseline, *, require_existing=False, recovering=False):
        """Inspect the union of old and target destinations before any publish."""
        target = self.catalog['releases'][self.target['commit']]
        old_copies, target_copies = self.copies(baseline), self.copies(target)
        issues = []
        for source, relative in (old_copies | target_copies).items():
            path = self.home / relative
            self.safe(path)
            expected = {baseline['files'][source]} if source in old_copies else set()
            if source in target_copies and (recovering or source not in old_copies):
                expected.add(target['files'][source])
            if path.exists() and not path.is_file():
                issues.append({'path': str(path), 'reason': 'Managed support destination is not a regular file'})
                continue
            actual = digest(path) if path.is_file() else None
            if actual not in expected and (path.exists() or require_existing and source in old_copies):
                issues.append({'path': str(path), 'expected': sorted(expected), 'actual': actual})
        return issues

    def external_conflicts(self, baseline, **options):
        issues = self.support_conflicts(baseline, **options)
        for relative in BACKUP_DATA:
            self.safe(self.home / relative, True)
        return issues

    def recovery_status(self, result, journal, check_active=True):
        transaction = self.state / journal['transaction']
        if transaction.parent != self.state or journal['target'] != self.target:
            raise ValueError('Interrupted migration belongs to a different bundle; restore that bundle to recover')
        stage, backup = transaction / 'stage', transaction / 'backup'
        old = self.catalog['releases'][journal['old']['commit']]
        target = self.catalog['releases'][self.target['commit']]
        started = (backup / 'runtime').exists() or not stage.exists() or journal['phase'] != 'prepared'
        candidate = stage if stage.exists() else self.root
        issues = self.candidate_conflicts(candidate, target)
        if json.loads((candidate / 'ASKA_PROFILE.json').read_text()) != self.target:
            issues.append({'path': str(candidate / 'ASKA_PROFILE.json'), 'reason': 'Staged profile identity differs'})
        if not started:
            issues.extend(self.candidate_conflicts(self.root, old, target))
        elif stage.exists() and self.root.exists():
            issues.append({'path': str(self.root), 'reason': 'Unexpected profile appeared during activation'})
        issues.extend(self.external_conflicts(old, recovering=started))
        for source in self.copies(target):
            path = transaction / 'support' / source
            self.safe(path)
            actual = digest(path) if path.is_file() else None
            if actual != target['files'][source]:
                issues.append({'path': str(path), 'expected': target['files'][source], 'actual': actual})
        result.update(state='conflict' if issues else 'eligible', recovery=True,
                      activation_started=started, current=journal['old'], conflicts=issues)
        if issues:
            return result
        running = active_processes(self.uid, self.home) if check_active else []
        if running:
            if started:
                result.update(state='failed', processes=running,
                              reason='Activation is incomplete. Stop all affected Lucid applications, then rerun recovery before launching the desktop.')
            else:
                result.update(state='deferred_active', processes=running)
        return result

    def inspect(self, check_active=True, *, ignore_journal=False):
        result = dict(uid=self.uid, home=str(self.home), state='unknown', target=self.target,
                      current=None, conflicts=[], required_bytes=0, backup=None, journal=None)
        try:
            if not self.home.is_dir():
                raise ValueError(f'Missing home directory: {self.home}')
            if os.geteuid() != self.uid or self.uid == 0:
                raise ValueError('Run profile operations as the affected non-root UID')
            self.safe(self.config)
            if self.journal.exists() and not ignore_journal:
                self.safe(self.state, True)
                journal = json.loads(self.journal.read_text())
                if not isinstance(journal, dict) or journal.get('phase') not in {'complete', 'deferred', 'prepared', 'runtime_saved', 'runtime_active'}:
                    raise ValueError('Invalid Lucid migration journal; preserve it for review')
                result['journal'] = str(self.journal)
                result['backup'] = str(self.state / journal['transaction'] / 'backup') if journal['transaction'] else None
                if journal['phase'] not in {'complete', 'deferred'}:
                    return self.recovery_status(result, journal, check_active)
            if not self.root.exists() and not self.root.is_symlink():
                result['state'] = 'absent'
                return result
            self.safe(self.root, True)
            commit_path = self.root / 'ASKA_COMMIT'
            if not commit_path.is_file():
                result.update(state='unsupported', reason='Missing managed ASKA_COMMIT; refusing to replace personal profile')
                return result
            commit = commit_path.read_text().strip()
            baseline = self.catalog['releases'].get(commit)
            if baseline is None:
                result.update(state='unsupported', reason=f'Unreviewed Lucid origin: {commit}')
                return result
            marker = self.root / 'ASKA_PROFILE.json'
            identity = json.loads(marker.read_text()) if marker.exists() else None
            result['current'] = identity or {'commit': commit, 'version': baseline['version'], 'legacy': True}
            if identity is not None and (not isinstance(identity, dict) or identity.get('commit') != commit or identity.get('schema') != self.target['schema']):
                result.update(state='unsupported', reason='Unsupported profile marker schema or commit')
                return result
            if not identity:
                provenance = self.config / 'hypr/.aska-profile'
                self.safe(provenance)
                if not provenance.is_file() or provenance.read_text().strip() != 'lucid':
                    result.update(state='unsupported', reason='Legacy adoption requires the managed Hyprland .aska-profile marker')
                    return result
            target_base = self.catalog['releases'][self.target['commit']]
            result['conflicts'] = self.candidate_conflicts(self.root, baseline, target_base)
            result['conflicts'].extend(self.external_conflicts(baseline, require_existing=bool(identity)))
            if result['conflicts']:
                result['state'] = 'conflict'
            elif identity == self.target:
                result['state'] = 'current'
            elif identity and identity.get('version') == self.target['version'] and identity.get('pkgrel', 0) > self.target['pkgrel']:
                result.update(state='unsupported', reason='Profile package revision is newer than this bundle; refusing downgrade')
            else:
                result['state'] = 'eligible'
                running = active_processes(self.uid, self.home) if check_active else []
                if running:
                    result.update(state='deferred_active', processes=running)
            size = sum(p.stat().st_size for p in self.root.rglob('*') if p.is_file())
            external_size = 0
            for relative in BACKUP_DATA:
                path = self.home / relative
                if path.is_file():
                    external_size += path.stat().st_size
                elif path.is_dir():
                    external_size += sum(p.stat().st_size for p in path.rglob('*') if p.is_file())
            result['required_bytes'] = 3 * size + external_size + 32 * 1024 * 1024
        except (OSError, ValueError, KeyError, TypeError) as error:
            result.update(state='conflict', reason=str(error))
        return result

    def validate_runtime(self):
        metadata = json.loads((self.runtime / 'ASKA_RUNTIME.json').read_text())
        if metadata != self.target:
            raise ValueError('Installed runtime does not match this bundle target; install its reviewed package first')
        baseline = self.catalog['releases'][self.target['commit']]
        for path in self.runtime.rglob('*'):
            if path.is_symlink():
                raise ValueError(f'Symlinked packaged runtime: {path}')
        issues = self.conflicts(self.runtime, baseline, mutable=False)
        actual = {str(p.relative_to(self.runtime)) for p in self.runtime.rglob('*') if p.is_file()}
        extra = actual - set(baseline['files']) - {'ASKA_COMMIT', 'ASKA_RUNTIME.json'}
        if issues or extra:
            raise ValueError(f'Packaged runtime failed source integrity: {json.dumps(issues)}; extra: {sorted(extra)}')

    def seed(self):
        self.validate_runtime()
        baseline = self.catalog['releases'][self.target['commit']]
        issues = self.external_conflicts(baseline)
        if issues:
            return dict(self.inspect(), state='conflict', conflicts=issues)
        self.config.mkdir(mode=0o700, parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='.aska-lucid.', dir=self.config))
        try:
            shutil.copytree(self.runtime, stage, dirs_exist_ok=True)
            for source, target in SEEDS.items():
                data = json.loads((stage / 'defaults' / source).read_text())
                if source == 'prefs.json':
                    override = self.config / 'lucid/aska-prefs.json'
                    self.safe(override)
                    data.update(json.loads(override.read_text()))
                atomic_json(stage / target, data)
            atomic_json(stage / 'luciddocks/pinned.json', {'pinnedApps': [
                {'appId': 'kitty', 'appKey': 'kitty', 'name': 'Terminal', 'command': 'kitty', 'iconName': 'kitty'},
                {'appId': 'google-chrome', 'appKey': 'google-chrome', 'name': 'Chrome', 'command': 'google-chrome-stable', 'iconName': 'google-chrome'}]})
            atomic_json(stage / 'ASKA_PROFILE.json', self.target)
            self.private_tree(stage)
            # Complete support seeding before publishing the new profile; a
            # failed first seed remains retryable with no half-ready runtime.
            issues = self.candidate_conflicts(stage, baseline)
            issues.extend(self.external_conflicts(baseline))
            if issues:
                return dict(self.inspect(), state='conflict', conflicts=issues)
            self.seed_support()
            issues = self.candidate_conflicts(stage, baseline)
            issues.extend(self.external_conflicts(baseline, require_existing=True))
            if issues:
                return dict(self.inspect(), state='conflict', conflicts=issues)
            stage.rename(self.root)
            sync_dir(self.config)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
        result = self.inspect()
        if result['state'] == 'current':
            result['state'] = 'seeded'
        return result

    @staticmethod
    def private_tree(root):
        root.chmod(0o700)
        for path in root.rglob('*'):
            path.chmod(0o700 if path.is_dir() or path.stat().st_mode & 0o111 else 0o600)

    def seed_support(self):
        baseline = self.catalog['releases'][self.target['commit']]
        mapping = self.copies(baseline) | DATA_COPIES
        for path in (self.runtime / 'support/lucid/themes').rglob('*'):
            if path.is_file():
                mapping[str(path.relative_to(self.runtime))] = '.config/lucid/themes/' + str(path.relative_to(self.runtime / 'support/lucid/themes'))
        for source, relative in mapping.items():
            target = self.home / relative
            # Admission validates existing support files before seeding.
            # Personal files are preserved, never replaced by this loop.
            if target.exists() or target.is_symlink():
                continue
            self.safe(target.parent)
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(self.runtime / source, target)
            target.chmod(0o700 if source in self.copies(baseline) else 0o600)
        theme = self.home / '.cache/current_theme'
        if not theme.exists() and not theme.is_symlink():
            self.safe(theme)
            theme.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            theme.write_text('matugen\n')
            theme.chmod(0o600)

    def checkpoint(self, journal, phase):
        journal['phase'] = phase
        atomic_json(self.journal, journal)

    def prepare(self):
        self.validate_runtime()
        status = self.inspect()
        if status['state'] not in {'eligible', 'deferred_active'}:
            raise ValueError(f'Profile changed during preflight: {json.dumps(status)}')
        if shutil.disk_usage(self.config).free < status['required_bytes']:
            raise ValueError('Insufficient free space for staged Lucid runtime and private backup')
        transaction = self.state / uuid.uuid4().hex
        transaction.mkdir(mode=0o700)
        stage = transaction / 'stage'
        shutil.copytree(self.runtime, stage)
        old = self.catalog['releases'][status['current']['commit']]
        for path in self.root.rglob('*'):
            if path.is_file():
                name = str(path.relative_to(self.root))
                if name in self.catalog['mutable_paths'] or name not in old['files'] and name not in {'ASKA_COMMIT', 'ASKA_RUNTIME.json', 'ASKA_PROFILE.json'}:
                    target = stage / name
                    if target.is_dir():
                        raise ValueError(f'Personal file collides with a staged directory: {path}')
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    shutil.copy2(path, target)
        atomic_json(stage / 'ASKA_PROFILE.json', self.target)
        self.private_tree(stage)
        issues = self.candidate_conflicts(stage, self.catalog['releases'][self.target['commit']])
        if issues:
            raise ValueError(f'Staged runtime failed validation: {json.dumps(issues)}')
        backup = transaction / 'backup'
        backup.mkdir(mode=0o700)
        for relative in BACKUP_DATA:
            source = self.home / relative
            if source.exists():
                destination = backup / 'data' / relative
                destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                if source.is_dir():
                    shutil.copytree(source, destination)
                else:
                    shutil.copy2(source, destination)
        self.private_tree(backup)
        target_base = self.catalog['releases'][self.target['commit']]
        copies = self.copies(target_base)
        for source in copies:
            destination = transaction / 'support' / source
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(self.runtime / source, destination)
            destination.chmod(0o700)
        journal = dict(transaction=transaction.name, phase='prepared', target=self.target,
                       old=status['current'], copies=copies, old_copies=self.copies(old))
        self.checkpoint(journal, 'prepared')
        return journal

    def activate(self, journal):
        transaction = self.state / journal['transaction']
        if transaction.parent != self.state or journal['target'] != self.target:
            raise ValueError('Interrupted migration belongs to a different bundle; restore that bundle to recover')
        stage, backup = transaction / 'stage', transaction / 'backup'
        status = self.inspect()
        if status['state'] != 'eligible':
            return status
        # Both paths may not exist simultaneously after an interrupted rename.
        if not (backup / 'runtime').exists():
            self.root.rename(backup / 'runtime')
            sync_dir(self.config)
            sync_dir(backup)
        self.checkpoint(journal, 'runtime_saved')
        if stage.exists():
            if self.root.exists():
                raise ValueError('Unexpected profile appeared during interrupted activation')
            stage.rename(self.root)
            sync_dir(self.config)
        self.checkpoint(journal, 'runtime_active')
        old = self.catalog['releases'][journal['old']['commit']]
        new = self.catalog['releases'][self.target['commit']]
        for source, relative in self.copies(new).items():
            target = self.home / relative
            self.safe(target)
            if target.exists() and digest(target) not in {old['files'].get(source), new['files'][source]}:
                raise ValueError(f'Copied helper changed during migration: {target}; backup: {backup}')
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix='.aska-helper-', dir=target.parent)
            temporary = Path(name)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write((transaction / 'support' / source).read_bytes())
                    stream.flush()
                    os.fsync(stream.fileno())
                temporary.chmod(0o700)
                if digest(temporary) != new['files'][source]:
                    raise ValueError(f'Staged support executable changed: {source}')
                temporary.replace(target)
                sync_dir(target.parent)
            finally:
                if temporary.exists():
                    temporary.unlink()
        # Removed support executables remain in the private backup only.
        for source, relative in self.copies(old).items():
            if source not in self.copies(new):
                path = self.home / relative
                self.safe(path)
                if path.exists():
                    if digest(path) != old['files'][source]:
                        raise ValueError(f'Removed helper changed during migration: {path}')
                    path.unlink()
        result = self.inspect(ignore_journal=True)
        result.update(backup=str(backup), journal=str(self.journal))
        if result['state'] != 'current':
            return result
        self.checkpoint(journal, 'complete')
        result['state'] = 'activated'
        return result

    def apply(self, allow_seed=False):
        status = self.inspect()
        if status['state'] in {'conflict', 'unsupported', 'unknown', 'failed'}:
            return status
        if status['state'] == 'current':
            if allow_seed:
                self.seed_support()
            return status
        if status['state'] == 'absent' and not allow_seed:
            return status
        if allow_seed and status['state'] == 'eligible' and not status.get('recovery'):
            try:
                self.validate_runtime()
            except (OSError, ValueError) as error:
                # Installing the CLI can precede installing its runtime target.
                # A verified old profile is still runnable; login must not turn
                # that ordering into a lockout. Explicit updater apply fails.
                return dict(status, state='deferred_package', reason=str(error))
        self.safe(self.state)
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.state.chmod(0o700)
        lock_path = self.state / 'lock'
        self.safe(lock_path)
        with lock_path.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            status = self.inspect()
            if status['state'] == 'absent':
                return self.seed() if allow_seed else status
            if status['state'] in {'current', 'conflict', 'unsupported', 'unknown', 'failed'}:
                return status
            if self.journal.exists():
                journal = json.loads(self.journal.read_text())
                if journal['phase'] not in {'complete', 'deferred'}:
                    if status['state'] == 'eligible' and not status.get('activation_started', True):
                        # A prepared transaction has not replaced user files.
                        # Its old profile may have been used since interruption
                        # or safe deferral; stage the latest personal data only
                        # after both the old and prior staged trees validate.
                        journal = self.prepare()
                    return self.activate(journal)
            if status['state'] == 'deferred_active':
                atomic_json(self.journal, dict(phase='deferred', transaction='', target=self.target))
                return dict(status, journal=str(self.journal))
            journal = self.prepare()
            return self.activate(journal)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['inspect', 'apply'])
    parser.add_argument('--home', type=Path, required=True)
    parser.add_argument('--uid', type=int, required=True)
    parser.add_argument('--runtime', type=Path, default=Path('/usr/share/aska/lucid'))
    parser.add_argument('--bundle', type=Path, default=BUNDLE)
    parser.add_argument('--seed', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    profile = None
    try:
        profile = Profile(args.home, args.uid, args.runtime, args.bundle)
        result = profile.inspect() if args.command == 'inspect' else profile.apply(args.seed)
    except (OSError, ValueError, KeyError, TypeError) as error:
        result = dict(state='failed', reason=str(error), home=str(args.home), uid=args.uid)
        if profile is not None:
            status = profile.inspect()
            result.update(journal=status.get('journal'), backup=status.get('backup'))
    print(json.dumps(result, sort_keys=True))
    return 1 if result['state'] in {'conflict', 'unsupported', 'unknown', 'failed'} else 0


if __name__ == '__main__':
    sys.exit(main())
