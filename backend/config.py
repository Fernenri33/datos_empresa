import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT = int(os.getenv("APP_PORT", "8000"))
AUTH_DB_PATH = Path(os.getenv('AUTH_DB_PATH', str(BASE_DIR / 'var' / 'auth.sqlite3')))
if not AUTH_DB_PATH.is_absolute():
    AUTH_DB_PATH = BASE_DIR / AUTH_DB_PATH
DATA_DB_PATH = Path(os.getenv('DATA_DB_PATH', str(BASE_DIR / 'var' / 'data.sqlite3')))
if not DATA_DB_PATH.is_absolute():
    DATA_DB_PATH = BASE_DIR / DATA_DB_PATH
AUTH_COOKIE_SECURE = os.getenv('AUTH_COOKIE_SECURE', 'false').lower() == 'true'
AUTH_SESSION_HOURS = int(os.getenv('AUTH_SESSION_HOURS', '8'))
if not 1 <= AUTH_SESSION_HOURS <= 168:
    raise ValueError('AUTH_SESSION_HOURS debe estar entre 1 y 168.')
