"""Small, agent-friendly client. No runtime dependencies outside Python."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.parse import urlsplit

COMMANDS = {
    'new': 'Create a dashboard directory from the React starter',
    'preview': 'Start local Vite preview using sample.json (Ctrl-C to stop)',
    'publish': 'Build here and publish to the configured server',
    'status': 'Show links, schedule and last refresh state',
    'refresh': 'Run the saved queries now without rebuilding',
    'revoke': 'Disable the current share link immediately',
    'share': 'Get a share link (create a new one if revoked)',
}


class NoRedirect(HTTPRedirectHandler):
    # Never forward a bearer token to a redirect target.
    def redirect_request(self, *args, **kwargs):
        return None


def request(slug, action, data=None):
    base = os.getenv('ARTIFACT_SERVER', 'http://localhost:8000').rstrip('/')
    token = os.getenv('ARTIFACT_TOKEN')
    if not token:
        raise ValueError('Set ARTIFACT_TOKEN to the server owner token.')
    url = urlsplit(base)
    if url.scheme != 'https' and not (url.scheme == 'http' and url.hostname in {'localhost', '127.0.0.1', '::1'}):
        raise ValueError('Use HTTPS for a remote ARTIFACT_SERVER.')
    req = Request(base + f'/api/artifacts/{slug}' + (f'/{action}' if action else ''),
                  data=None if data is None else json.dumps(data).encode(),
                  headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    try:
        with build_opener(NoRedirect()).open(req, timeout=180) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ValueError(f'HTTP {exc.code}: {exc.read(1024).decode(errors="replace")}') from exc


def npm(*args):
    exe = shutil.which('npm.cmd' if os.name == 'nt' else 'npm')
    if not exe:
        raise ValueError('Install Node.js 22.12+ with npm for preview/publish.')
    subprocess.run([exe, *args], check=True, stdout=sys.stderr)


def run(args):
    root = Path.cwd()
    if args.cmd == 'new':
        if not re.fullmatch(r'[a-z][a-z0-9-]{0,62}', args.name):
            raise ValueError('Use a lowercase slug starting with a letter (max 63 characters).')
        dest = root / args.name
        shutil.copytree(Path(__file__).with_name('template'), dest)
        (dest / 'artifact.json').write_text(json.dumps({'slug': args.name, 'refresh_minutes': 60}, indent=2) + '\n')
        (dest / '.gitignore').write_text('node_modules/\ndist/\n.env\n')
        return {'directory': str(dest), 'next': f'cd {args.name} && artifact preview'}
    cfg = json.loads((root / 'artifact.json').read_text())
    slug = cfg['slug']
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,62}', slug):
        raise ValueError('Invalid slug in artifact.json')
    if args.cmd in ('preview', 'publish'):
        if not (root / 'node_modules').exists():
            npm('ci')
        if args.cmd == 'preview':
            npm('run', 'dev')
            return {'stopped': True}
        npm('run', 'build')
        if set((root / 'dist').iterdir()) != {root / 'dist/index.html'}:
            raise ValueError('The build must produce only dist/index.html. Inline all assets.')
        queries = {p.stem: p.read_text(encoding='utf8') for p in sorted((root / 'queries').glob('*.sql'))}
        return request(slug, '', {'html': (root / 'dist/index.html').read_text(encoding='utf8'),
                                  'queries': queries, 'refresh_minutes': cfg['refresh_minutes']})
    return request(slug, '' if args.cmd == 'status' else args.cmd, None if args.cmd == 'status' else {})


def main():
    p = argparse.ArgumentParser(description='Share interactive dashboards backed by SQL snapshots.',
        epilog='Start: artifact new sales → cd sales → artifact preview → artifact publish --json. '
               'Remote commands read ARTIFACT_SERVER and ARTIFACT_TOKEN from the environment.')
    subs = p.add_subparsers(dest='cmd', required=True)
    for cmd, help_text in COMMANDS.items():
        sub = subs.add_parser(cmd, help=help_text, description=help_text)
        sub.add_argument('--json', action='store_true', help='Emit one JSON result to stdout, including on failure')
        if cmd == 'new':
            sub.add_argument('name', help='lowercase slug, e.g. sales')
    args = p.parse_args()
    try:
        result = run(args)
    except (OSError, KeyError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
        if args.json:
            print(json.dumps({'error': str(exc)}))
        else:
            print(f'Error: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(result) if args.json else '\n'.join(f'{k}: {v}' for k, v in result.items()))
    return 0

if __name__ == '__main__':
    sys.exit(main())
