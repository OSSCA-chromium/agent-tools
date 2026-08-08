#!/usr/bin/env python3
"""Installs Chromium in-tree agent skills for Claude Code and Codex CLI.

Chromium ships agent skills (SKILL.md directories) under //agents. This
script symlinks them into the locations each agent actually scans:

  Claude Code : <src>/.claude/skills/<name>   (project-level)
  Codex CLI   : <src>/.agents/skills/<name>   (project-level; the
                agentskills.io standard path, also read by Antigravity)

Both targets are kept out of `git status` via a local gitignore. Earlier
versions installed Codex skills user-globally into $CODEX_HOME/skills;
--uninstall still cleans those up.

OSSCA custom skills placed in the `skills/` directory next to this script
are installed the same way (skill set name: "ossca").

Gemini CLI / Antigravity users should use the upstream tools instead:
  vpython3 agents/skills/setup.py link <name>
  vpython3 agents/extensions/install.py add <name>

Usage:
  python3 install-skills.py --src ~/chromium/src   # install everything
  python3 install-skills.py --list                 # preview only
  python3 install-skills.py --sets core code-health
  python3 install-skills.py --agents claude
  python3 install-skills.py --uninstall            # remove our links

The Chromium checkout is located from, in order: --src, the CHROMIUM_SRC
environment variable, or walking up from the current directory.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

# Skill sets: label -> directory (relative to the Chromium src root) whose
# immediate subdirectories containing a SKILL.md are installable skills.
SKILL_SETS = {
    'core': 'agents/skills',
    'shared': 'agents/shared/skills',
    'code-health': 'agents/projects/code-health',
    'bedrock': 'agents/projects/bedrock',
    # Special set: OSSCA custom skills shipped alongside this script.
    'ossca': None,
}
DEFAULT_SETS = list(SKILL_SETS)
AGENTS = ['claude', 'codex']


def find_src_root(explicit: Path | None) -> Path | None:
    """Locates the Chromium src root via --src, $CHROMIUM_SRC, or cwd."""
    if explicit:
        return explicit.resolve()
    env = os.environ.get('CHROMIUM_SRC')
    if env:
        return Path(env).expanduser().resolve()
    for candidate in [Path.cwd(), *Path.cwd().parents]:
        if (candidate / 'agents' / 'skills').is_dir():
            return candidate
    return None


def set_base_dir(set_name: str, src: Path) -> Path:
    if set_name == 'ossca':
        return SCRIPT_DIR / 'skills'
    return src / SKILL_SETS[set_name]


def discover_skills(src: Path, sets: list[str]) -> dict[str, Path]:
    """Returns {skill_name: absolute_skill_dir} for the requested sets.

    First set wins on name collisions (a warning is printed).
    """
    skills: dict[str, Path] = {}
    for set_name in sets:
        base = set_base_dir(set_name, src)
        if not base.is_dir():
            if set_name != 'ossca':  # skills/ is optional in this repo
                print(f'warning: skill set "{set_name}" not found at {base}')
            continue
        for entry in sorted(base.iterdir()):
            if not (entry / 'SKILL.md').is_file():
                continue
            if entry.name in skills:
                print(f'warning: duplicate skill name "{entry.name}" in '
                      f'{set_name}; keeping {skills[entry.name]}')
                continue
            skills[entry.name] = entry.resolve()
    return skills


def target_dir(agent: str, src: Path) -> Path:
    if agent == 'claude':
        return src / '.claude' / 'skills'
    return src / '.agents' / 'skills'


def legacy_codex_dir() -> Path:
    codex_home = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex'))
    return codex_home / 'skills'


def ensure_gitignored(dest: Path) -> None:
    """Keeps the install directory out of `git status`.

    A plain `*` also ignores the .gitignore file itself, so the whole
    directory disappears from status. Existing files are left untouched
    (Chromium tracks its own .claude/skills/.gitignore).
    """
    gitignore = dest / '.gitignore'
    if not gitignore.exists():
        gitignore.write_text('*\n')


def link_path_for(src: Path, dest: Path, skill_dir: Path) -> Path:
    """Relative links for sources inside the checkout, absolute otherwise."""
    if skill_dir.is_relative_to(src):
        return Path(os.path.relpath(skill_dir, dest))
    return skill_dir


def install(agent: str, src: Path, skills: dict[str, Path],
            force: bool, dry_run: bool) -> tuple[int, int]:
    dest = target_dir(agent, src)
    dest.mkdir(parents=True, exist_ok=True)
    if not dry_run:
        ensure_gitignored(dest)
    created = skipped = 0
    for name, skill_dir in skills.items():
        link = dest / name
        wanted = link_path_for(src, dest, skill_dir)
        if link.is_symlink():
            if link.resolve() == skill_dir:
                skipped += 1
                continue
            if not force:
                print(f'  [{agent}] skip {name}: exists, points elsewhere '
                      f'(-> {os.readlink(link)}); use --force to replace')
                skipped += 1
                continue
            if not dry_run:
                link.unlink()
        elif link.exists():
            print(f'  [{agent}] skip {name}: {link} exists and is not a '
                  f'symlink; refusing to touch it')
            skipped += 1
            continue
        if dry_run:
            print(f'  [{agent}] would link {name} -> {wanted}')
        else:
            os.symlink(wanted, link, target_is_directory=True)
        created += 1
    return created, skipped


def uninstall(agent: str, src: Path, dry_run: bool) -> int:
    """Removes only symlinks pointing into <src>/agents or our skills/."""
    dests = [target_dir(agent, src)]
    if agent == 'codex':
        # Older versions installed user-globally; clean those up too.
        dests.append(legacy_codex_dir())
    managed_roots = [(src / 'agents').resolve(),
                     (SCRIPT_DIR / 'skills').resolve()]
    removed = 0
    for dest in dests:
        if not dest.is_dir():
            continue
        for link in sorted(dest.iterdir()):
            if not link.is_symlink():
                continue
            try:
                resolved = link.resolve()
            except OSError:
                continue
            if not any(resolved.is_relative_to(root)
                       for root in managed_roots):
                continue
            if dry_run:
                print(f'  [{agent}] would remove {link.name}')
            else:
                link.unlink()
            removed += 1
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--src', type=Path,
                        help='Chromium src root (default: $CHROMIUM_SRC or '
                             'auto-detect from cwd)')
    parser.add_argument('--agents', nargs='+', choices=AGENTS, default=AGENTS,
                        help='which agents to install for (default: all)')
    parser.add_argument('--sets', nargs='+', choices=list(SKILL_SETS),
                        default=DEFAULT_SETS,
                        help='which skill sets to install (default: all)')
    parser.add_argument('--list', action='store_true',
                        help='list discovered skills and exit')
    parser.add_argument('--uninstall', action='store_true',
                        help='remove links previously created by this script')
    parser.add_argument('--force', action='store_true',
                        help='replace links that point elsewhere')
    parser.add_argument('--dry-run', action='store_true',
                        help='print actions without changing anything')
    args = parser.parse_args()

    src = find_src_root(args.src)
    if src is None or not (src / 'agents' / 'skills').is_dir():
        print('error: could not locate a Chromium checkout.\n'
              'Pass --src /path/to/chromium/src or set CHROMIUM_SRC.')
        return 1

    if args.uninstall:
        for agent in args.agents:
            removed = uninstall(agent, src, args.dry_run)
            print(f'{agent}: removed {removed} link(s)')
        return 0

    skills = discover_skills(src, args.sets)
    if args.list:
        width = max(len(n) for n in skills) if skills else 0
        for name, path in skills.items():
            shown = path.relative_to(src) if path.is_relative_to(src) \
                else path
            print(f'{name.ljust(width)}  {shown}')
        print(f'\n{len(skills)} skill(s) in sets: {", ".join(args.sets)}')
        return 0

    print(f'Installing {len(skills)} skill(s) from {src}')
    for agent in args.agents:
        created, skipped = install(agent, src, skills, args.force,
                                   args.dry_run)
        print(f'{agent}: {created} linked, {skipped} skipped '
              f'-> {target_dir(agent, src)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
