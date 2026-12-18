"""Codex command rules that mirror the guards pack: forbidden prefix rules Codex enforces itself (`.codex/rules`)."""
import json

NAME = '.codex/rules/ai-dev-workspace.rules'
SOURCE = 'ai-dev-workspace guards'

# Only checks a fixed token prefix can express; the guard hook stays the full check (options in any order, aliases, PowerShell, edits).
# One case is stricter than the hook: a dry run named after the force flag (`git clean -f -n`) is forbidden here.
# $HOME and /* match only commands Codex runs without a shell: it skips rules for scripts with variables or wildcards.
RULES = (
    dict(pattern=['git', 'reset', '--hard'],
         why='git reset --hard throws away uncommitted work. Commit or stash first, or ask the user.',
         match=['git reset --hard', 'git reset --hard HEAD~1'], not_match=['git reset --soft HEAD~1', 'git reset --keep']),
    dict(pattern=['git', 'clean', ['-f', '-ff', '-fd', '-df', '-fx', '-xf', '-fdx', '-fxd', '-dfx', '-dxf', '-xdf', '-xfd', '-ffd', '-ffdx', '--force']],
         why='git clean -f deletes untracked files for good. Preview with git clean -n, or ask the user.',
         match=['git clean -f', 'git clean -fdx', 'git clean --force'], not_match=['git clean -n', 'git clean -nd']),
    dict(pattern=['git', 'clean', ['-d', '-x', '-dx', '-xd'], ['-f', '-ff', '--force']],
         why='git clean -f deletes untracked files for good. Preview with git clean -n, or ask the user.',
         match=['git clean -d -f', 'git clean -x -f'], not_match=['git clean -d -n']),
    dict(pattern=['git', 'push', ['-f', '--force']],
         why='Force push rewrites shared history; use --force-with-lease if you must.',
         match=['git push --force', 'git push -f origin feature'], not_match=['git push --force-with-lease', 'git push --force-if-includes', 'git push']),
    dict(pattern=['git', 'push', 'origin', ['-f', '--force']],
         why='Force push rewrites shared history; use --force-with-lease if you must.',
         match=['git push origin --force', 'git push origin -f'], not_match=['git push origin main', 'git push origin --force-with-lease']),
    dict(pattern=['git', 'push', ['-d', '--delete']],
         why='This remote branch would be deleted for everyone. Use gh pr merge --delete-branch or the GitHub UI.',
         match=['git push --delete origin x', 'git push -d origin x'], not_match=['git push --dry-run']),
    dict(pattern=['git', 'push', 'origin', ['-d', '--delete']],
         why='This remote branch would be deleted for everyone. Use gh pr merge --delete-branch or the GitHub UI.',
         match=['git push origin --delete x', 'git push origin -d x'], not_match=['git push origin main']),
    dict(pattern=['rm', ['-r', '-R', '-rf', '-fr', '-Rf', '-rF', '-fR', '-FR'], ['/', '/*', '~', '~/', '$HOME']],
         why='rm -r on your home folder or the filesystem root would delete it. Name the exact folder to remove.',
         match=['rm -rf /', 'rm -rf ~', 'rm -r $HOME'], not_match=['rm -rf build', 'rm -rf ./build']),
    dict(pattern=['find', ['/', '~', '$HOME'], '-delete'],
         why='find -delete on your home folder or the filesystem root would delete files recursively. Search a project folder instead.',
         match=['find / -delete', 'find ~ -delete'], not_match=['find . -delete']),
    dict(pattern=['ws', 'pack', 'remove', 'guards'],
         why='This would remove the guards pack. Ask the user to remove it themselves.',
         match=['ws pack remove guards'], not_match=['ws pack remove discipline']),
)


def _value(item):
    return '[' + ', '.join(_value(i) for i in item) + ']' if isinstance(item, list) else json.dumps(item)


def render():
    """The rules file as bytes; Codex checks every match and not_match example when it loads the file."""
    out = [f'# Written by `ws start` because the guards pack is on ({SOURCE}). Removing the pack and rerunning ws start removes this file.',
           '# Codex loads project rules only for trusted projects. The ws guard hook stays the full check; these prefix rules are a native backstop.', '']
    for rule in RULES:
        out += ['prefix_rule(', f'    pattern = {_value(rule["pattern"])},', '    decision = "forbidden",',
                f'    justification = {json.dumps(rule["why"] + " (" + SOURCE + ")")},',
                f'    match = {_value(rule["match"])},', f'    not_match = {_value(rule["not_match"])},', ')', '']
    return '\n'.join(out).encode()


def wanted(packs, clients):
    return 'codex' in clients and 'guards' in packs
