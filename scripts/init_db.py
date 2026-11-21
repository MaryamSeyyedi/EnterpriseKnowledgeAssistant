import sys
import os
from pathlib import Path

from dotenv import load_dotenv
import psycopg


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT/'.env')
SCHEMA = ROOT / 'infra' / 'schema.sql'
REQUIRED = ('documents', 'feedback', 'audit_events', 'approvals', 'chat_messages')


def main():
    
    url = os.getenv('DATABASE_URL', '').strip()
    if not url or 'YOUR_' in url or 'USERNAME:' in url:
        print('Set DATABASE_URL in .env')
        return 1
    if not SCHEMA.is_file():
        print('Schema not found')
        return 1
    
    print(f"Connecting to PostgreSQL...")
    try:
        with psycopg.connect(url, connect_timeout=20) as conn:
            with conn.transaction():
                conn.execute(SCHEMA.read_text(encoding='utf-8'))
            with conn.cursor() as cur:
                cur.execute('SELECT current_database()')
                dbname = cur.fetchone()[0]
                cur.execute('SELECT to_regclass(%s)', ('public.chat_messages',))
                # if cur.fetchone()[0] is None:
                #     raise RuntimeError('chat_messages table is not created')
                for table in REQUIRED:
                    cur.execute('SELECT to_regclass(%s)', ('public.{table}',))
                    if cur.fetchone()[0] is None:
                        raise RuntimeError('{table} table is not created')
        print(f"Database {dbname} is initialized successfully with {len(REQUIRED)} tables")
        return 0
    except Exception as e:
        print(f"Error initializing the database: {type(e).__name__} - {e}")
        return 1
    
       
if __name__ == "__main__":
    sys.exit(main())