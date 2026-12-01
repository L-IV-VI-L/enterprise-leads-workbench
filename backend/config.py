import os
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT / 'frontend'
DATA_DIR = Path(os.environ.get('WORKBENCH_DATA_DIR') or ROOT / '.data')
AUTH_DB = Path(os.environ.get('WORKBENCH_AUTH_DB') or DATA_DIR / 'workbench-auth.sqlite3')
AI_DB = Path(os.environ.get('WORKBENCH_AI_DB') or DATA_DIR / 'ai-writing.sqlite3')

PUBLIC_ORIGIN = os.environ.get('WORKBENCH_PUBLIC_ORIGIN', '').strip().lower().rstrip('/')
PUBLIC_HOST = urlsplit(PUBLIC_ORIGIN).hostname
if PUBLIC_ORIGIN and (not PUBLIC_HOST or PUBLIC_ORIGIN != f'https://{PUBLIC_HOST}'):
    raise ValueError('WORKBENCH_PUBLIC_ORIGIN 应为 HTTPS 域名，例如 https://leads.example.com。')

ALLOWED_HOSTS = ['127.0.0.1', 'localhost', PUBLIC_HOST or 'testserver']
