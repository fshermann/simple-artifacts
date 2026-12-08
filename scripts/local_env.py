"""Generate git-ignored local development credentials, once."""
import os
import secrets

if __name__ == '__main__':
    try:
        fd = os.open('.env', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise SystemExit('.env already exists; leaving it unchanged.')
    with os.fdopen(fd, 'w') as f:
        f.write(f'ARTIFACT_TOKEN={secrets.token_urlsafe(32)}\nMINIO_ROOT_USER=artifactlocal\nMINIO_ROOT_PASSWORD={secrets.token_urlsafe(32)}\n')
    print('Created .env. Docker Compose reads it automatically.')
