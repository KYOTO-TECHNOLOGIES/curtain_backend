"""Take a deployment backup inside this project before applying migrations."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone

project_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_dir))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'curtain_master.settings')
import django
django.setup()
from django.conf import settings

config = settings.DATABASES['default']
backup_dir = project_dir / '.tools' / 'backups'
backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
if config['ENGINE'].endswith('postgresql'):
    target = backup_dir / f'database-{stamp}.dump'
    env = os.environ.copy()
    for key, name in [('PGPASSWORD', 'PASSWORD'), ('PGUSER', 'USER'), ('PGHOST', 'HOST'), ('PGPORT', 'PORT')]:
        if config.get(name):
            env[key] = str(config[name])
    with target.open('xb') as output:
        os.chmod(target, 0o600)
        subprocess.run(['pg_dump', '--format=custom', '--no-owner', '--dbname', str(config['NAME'])],
                       stdout=output, env=env, check=True)
elif config['ENGINE'].endswith('sqlite3'):
    target = backup_dir / f'database-{stamp}.sqlite3'
    with sqlite3.connect(config['NAME']) as source, sqlite3.connect(target) as destination:
        source.backup(destination)
    os.chmod(target, 0o600)
else:
    raise RuntimeError('Configure a database backup for this database engine before deploying.')
if not target.stat().st_size:
    raise RuntimeError('Database backup is empty; migrations were not started.')
print(f'Database backup created: {target.name}')
