import json
from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row

from src.enterpriseknowledgeassistant.config import get_settings


@contextmanager
def connection():
    
    url = get_settings().database_url
    if not url:
        raise RuntimeError("Please set database_url in .env")
    with psycopg.connect(
        url,
        row_factory=dict_row,
        connect_timeout=10
    ) as conn:
        yield conn
        
        
def audit(connection, actor, tenant, action, detail):
    
    connection.execute('INSERT INTO audit_events (actor,tenant_id,action,detail) VALUES (%s,%s,%s,%s)', (actor, tenant, action, json.dumps(detail)))