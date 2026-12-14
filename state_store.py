"""Persist only state.json on an independent, orphan bot-state branch.

Uses Git's authenticated origin configured by actions/checkout. No checkout,
reset, force push or modification of the source branch/index is performed.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

from poll_state import POLL_FILE, envelope, load_poll_info, read_envelope, read_state, load_state, validate_poll, write_envelope

ROOT = Path(__file__).resolve().parent
REVISION = POLL_FILE.with_name('revision.json')
REF = 'refs/heads/bot-state'


def git(*args: str, content: str | None = None) -> str:
    result = subprocess.run(
        ['git', *args], cwd=ROOT, input=content.encode('utf-8') if content is not None else None,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, 'GIT_AUTHOR_NAME': 'github-actions[bot]',
             'GIT_AUTHOR_EMAIL': 'github-actions[bot]@users.noreply.github.com',
             'GIT_COMMITTER_NAME': 'github-actions[bot]',
             'GIT_COMMITTER_EMAIL': 'github-actions[bot]@users.noreply.github.com'},
    )
    if result.returncode:
        # Avoid printing credential-bearing remote URLs or environment values.
        raise RuntimeError(f'Operazione Git {args[0]} fallita. Verifica accesso e permessi; lo stato non è stato sovrascritto.')
    return result.stdout.decode('utf-8').strip()


def restore() -> None:
    remote = git('ls-remote', '--heads', 'origin', REF)
    revision = None
    state = envelope(None)
    if remote:
        git('fetch', '--no-tags', 'origin', REF)
        revision = git('rev-parse', 'FETCH_HEAD')
        data = json.loads(git('show', f'{revision}:state.json'))
        state = read_state(data)
    write_envelope(state)
    REVISION.write_text(json.dumps({'commit': revision}), encoding='utf-8')
    print('Stato ripristinato da bot-state.' if revision else 'Nessun bot-state: inizializzazione pulita.')


def persist() -> None:
    if not POLL_FILE.exists():
        raise RuntimeError('Stato locale mancante: salvataggio annullato per non perdere il sondaggio remoto.')
    revision = json.loads(REVISION.read_text(encoding='utf-8'))['commit']
    content = json.dumps(load_state(), indent=2) + '\n'
    if revision and git('show', f'{revision}:state.json') == content.strip():
        print('Stato invariato: nessun commit necessario.')
        return
    blob = git('hash-object', '-w', '--stdin', content=content)
    tree = git('mktree', content=f'100644 blob {blob}\tstate.json\n')
    parents = ['-p', revision] if revision else []
    commit = git('commit-tree', tree, *parents, '-m', 'Save bot state [skip ci]')
    # Non-fast-forward rejection protects concurrent remote changes.
    git('push', 'origin', f'{commit}:{REF}')
    REVISION.write_text(json.dumps({'commit': commit}), encoding='utf-8')
    print('Stato salvato esclusivamente su bot-state.')


def import_legacy(path: str) -> None:
    poll = validate_poll(json.loads(Path(path).read_text(encoding='utf-8')))
    restore()
    if load_poll_info() is not None:
        raise RuntimeError('Esiste già un sondaggio attivo: importazione annullata.')
    write_envelope(envelope(poll))
    persist()


if __name__ == '__main__':
    if not os.environ.get('GITHUB_REPOSITORY_ID'):
        raise SystemExit('GITHUB_REPOSITORY_ID richiesto: usa l’identificativo del repository di destinazione.')
    if len(sys.argv) == 2 and sys.argv[1] == 'restore':
        restore()
    elif len(sys.argv) == 2 and sys.argv[1] == 'save':
        persist()
    elif len(sys.argv) == 3 and sys.argv[1] == 'import-legacy':
        import_legacy(sys.argv[2])
    else:
        raise SystemExit('Uso: state_store.py restore | save | import-legacy FILE')
