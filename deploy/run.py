import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse


def configure_environment():
    url = os.environ.get('DATABASE_URL', '')
    if url.startswith(('postgres://', 'postgresql://')):
        os.environ['DATABASE_URL'] = 'postgresql+psycopg://' + url.split('://', 1)[1]
    public = (os.environ.get('PUBLIC_BASE_URL') or os.environ.get('RENDER_EXTERNAL_URL') or '').rstrip('/')
    parsed = urlparse(public)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path:
        raise RuntimeError('PUBLIC_BASE_URL must be the public HTTPS origin')
    os.environ['PUBLIC_BASE_URL'] = public
    os.environ.setdefault('EMAIL_VERIFICATION_URL', public + '/verify-email')
    os.environ.setdefault('PASSWORD_RESET_URL', public + '/reset-password')


def main():
    configure_environment()
    migration_env = dict(os.environ)
    direct = migration_env.get('DATABASE_URL_UNPOOLED', migration_env['DATABASE_URL'])
    if direct.startswith(('postgres://', 'postgresql://')):
        direct = 'postgresql+psycopg://' + direct.split('://', 1)[1]
    migration_env['DATABASE_URL'] = direct
    subprocess.run([sys.executable, '-m', 'alembic', '-c',
                    str(Path(__file__).resolve().parents[1] / 'backend/alembic.ini'), 'upgrade', 'head'],
                   env=migration_env, check=True)
    import uvicorn
    uvicorn.run('deploy.application:app', host='0.0.0.0', port=int(os.environ.get('PORT', '10000')),
                proxy_headers=True, forwarded_allow_ips='*', access_log=False, workers=1)


if __name__ == '__main__':
    main()
