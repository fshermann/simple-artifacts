import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from flask import Flask, Response, abort, request
from werkzeug.exceptions import HTTPException
from .source import Source
from .store import Catalog, Objects

SLUG = re.compile(r'[a-z][a-z0-9-]{0,62}')
DATASET = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,62}')
HEAD = re.compile(r'<head\s*>', re.I)
LOG = logging.getLogger(__name__)


def create_app():
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 5_000_000
    owner = os.environ['ARTIFACT_TOKEN']
    if len(owner) < 24 or not owner.isascii():
        raise ValueError('ARTIFACT_TOKEN must have at least 24 ASCII characters')
    public = os.environ['PUBLIC_BASE_URL'].rstrip('/')
    catalog = Catalog(os.environ['DATABASE_URL'])
    source = Source(os.environ['SOURCE_DATABASE_URL'])
    objects = Objects()
    # Single server process. Readers never wait for a slow refresh.
    writer = threading.Lock()

    @app.before_request
    def auth():
        if request.path.startswith('/api/') and not hmac.compare_digest(
                request.headers.get('Authorization', '').encode(), ('Bearer ' + owner).encode()):
            abort(401, 'Valid owner bearer token required')

    @app.after_request
    def headers(r):
        r.headers.update({'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
                          'X-Content-Type-Options': 'nosniff'})
        return r

    @app.errorhandler(HTTPException)
    def problem(exc):
        return {'error': exc.description}, exc.code

    def need(**where):
        row = catalog.get(**where)
        if row is None:
            abort(404, 'Dashboard not found')
        return row

    def info(row):
        return {'slug': row['slug'], 'share_url': public + '/s/' + row['share_key'] if row['share_key'] else None,
                'manage_url': public + '/manage/' + row['slug'], 'refreshed_at': row['refreshed_at'],
                'refresh_minutes': row['minutes'], 'next_refresh_epoch': row['due'], 'last_error': row['error']}

    def write(slug, html, queries, minutes, row):
        snapshot = source.snapshot(queries)
        key = objects.put(slug, html, snapshot)
        fields = dict(object_key=key, queries=json.dumps(queries), minutes=minutes, error=None,
                      refreshed_at=snapshot['refreshed_at'], due=time.time() + minutes * 60 if minutes else None)
        if row is None:
            fields['share_key'] = secrets.token_urlsafe(32)
        catalog.save(slug, new=row is None, **fields)

    def refresh(row):
        try:
            html = objects.read(row['object_key'])['html']
            write(row['slug'], html, json.loads(row['queries']), row['minutes'], row)
        except Exception as exc:
            # Do not persist driver messages: they can contain SQL or row values.
            msg = f'Refresh failed ({type(exc).__name__}); previous snapshot retained.'
            catalog.save(row['slug'], error=msg, due=time.time() + row['minutes'] * 60 if row['minutes'] else None)
            raise RuntimeError(msg) from exc

    def tick():
        for slug in catalog.due(time.time()):
            with writer:
                row = need(slug=slug)
                if row['due'] and row['due'] <= time.time():
                    try:
                        refresh(row)
                    except RuntimeError as exc:
                        LOG.warning('%s: %s', slug, exc)
    app.extensions['refresh_due'] = tick

    @app.get('/healthz')
    def health():
        return {'ok': True}

    @app.route('/api/artifacts/<slug>', methods=['GET', 'POST'])
    def artifact(slug):
        if not SLUG.fullmatch(slug):
            abort(400, 'Invalid slug')
        if request.method == 'GET':
            return info(need(slug=slug))
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400, 'Expected a JSON object')
        html, queries, minutes = (data.get(k) for k in ('html', 'queries', 'refresh_minutes'))
        if not isinstance(html, str) or len(html.encode()) > 3_000_000 or not HEAD.search(html):
            abort(400, 'Expected a single HTML document with <head>, max 3 MB')
        if type(minutes) is not int or not 0 <= minutes <= 525600:
            abort(400, 'refresh_minutes must be 0–525600')
        if not isinstance(queries, dict) or not 1 <= len(queries) <= 10 or not all(
            DATASET.fullmatch(k) and isinstance(v, str) and 0 < len(v.strip()) <= 16000 for k,v in queries.items()):
            abort(400, 'Provide 1–10 named SQL queries of at most 16000 characters each')
        with writer:
            try:
                write(slug, html, queries, minutes, catalog.get(slug=slug))
            except Exception as exc:
                abort(422, f'Publish failed ({type(exc).__name__}); check query, source and storage. No version replaced.')
            return info(need(slug=slug))

    @app.post('/api/artifacts/<slug>/<action>')
    def action(slug, action):
        with writer:
            row = need(slug=slug)
            if action == 'refresh':
                try:
                    refresh(row)
                except RuntimeError as exc:
                    abort(422, str(exc))
            elif action == 'revoke':
                catalog.save(slug, share_key=None)
            elif action == 'share':
                if not row['share_key']:
                    catalog.save(slug, share_key=secrets.token_urlsafe(32))
            else:
                abort(404)
            return info(need(slug=slug))

    @app.get('/s/<key>')
    def view(key):
        obj = objects.read(need(share_key=key)['object_key'])
        safe_json = json.dumps(obj['snapshot']).replace('<', r'\u003c')
        html = HEAD.sub(lambda m: m[0] + '<script type="application/json" id="artifact-data">' + safe_json + '</script>', obj['html'], count=1)
        r = Response(html, mimetype='text/html')
        r.headers['Content-Security-Policy'] = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
            "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; form-action 'none'; base-uri 'none'")
        return r

    @app.get('/manage/<slug>')
    def manage(slug):
        if not SLUG.fullmatch(slug):
            abort(404)
        # No embedded artifact HTML and no token persistence.
        return Response('''<!doctype html><html lang="en"><meta charset="utf-8"><title>Refresh dashboard</title>
<h1>Refresh dashboard</h1><form><label>Owner token <input type="password" autocomplete="off" required></label>
<button>Refresh now</button></form><p role="status"></p><script>
const form=document.querySelector('form'), input=form.querySelector('input'), btn=form.querySelector('button'), out=document.querySelector('p');
form.onsubmit=async e=>{e.preventDefault();btn.disabled=true;out.textContent='Refreshing…';try{
const res=await fetch('/api/artifacts/SLUG/refresh',{method:'POST',headers:{Authorization:'Bearer '+input.value}});
const body=await res.json();out.textContent=res.ok?'Updated '+body.refreshed_at:body.error;
}catch{out.textContent='Could not reach the server.'}finally{btn.disabled=false;input.value=''}};</script></html>'''.replace('SLUG', slug),
            mimetype='text/html', headers={'Content-Security-Policy': "default-src 'none'; form-action 'none'; frame-ancestors 'none'; script-src 'unsafe-inline'; connect-src 'self'"})

    return app
