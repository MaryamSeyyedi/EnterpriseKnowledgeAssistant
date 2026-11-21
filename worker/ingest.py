import io
import logging
from pathlib import Path
from pypdf import PdfReader
from docx import Document

from src.enterpriseknowledgeassistant.aws import get_client, embed
from src.enterpriseknowledgeassistant.config import get_settings
from src.enterpriseknowledgeassistant.vector import upsert
from src.enterpriseknowledgeassistant.db import connection, audit
from src.enterpriseknowledgeassistant.observability import initialize, trace


initialize()

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger('worker')


def parse(blob: bytes, suffix: str):
    
    if suffix == '.pdf':
        reader = PdfReader(io.BytesIO(blob))
        return [(i+1, page.extract_text() or '') for i, page in enumerate(reader.pages)]
    if suffix == ".docx":
        doc = Document(io.BytesIO(blob))
        return [(1, '\n'.join(paragraph.text for paragraph in doc.paragraphs))]
    return [(1, blob.decode('utf-8'))]


def chunks(text, size=1200, overlap=180):
    
    text = ' '.join(text.split())
    position = 0
    while position < len(text):
        yield(text[position: position + size])
        if position + size > len(text):
            break
        position += size - overlap
        
    
@trace('process_s3_key')
def process_s3_key(key):
    
    settings = get_settings()
    with connection() as conn:
        document = conn.execute('SELECT * FROM documents WHERE s3_key=%s FOR UPDATE', (key,)).fetchone()
        if not document or document['status'] == 'ready':
            return
        if document['status'] not in ('pending', 'failed'):
            return
        conn.execute("UPDATE documents SET status='processing' WHERE id=%s",(doc['id'],))
    try:
        object = get_client('s3').get_object(Bucket=settings.s3_bucket, Key=key)
        if object['ContentLength'] > settings.max_upload_bytes:
            raise ValueError("Too large to upload")
        blob = object['Body'].read(settings.max_upload_bytes + 1)
        if len(blob) > settings.max_upload_bytes:
            raise ValueError("Too large to upload")
        if Path(key).suffix.lower() == '.pdf' and not blob.startswith(b'%PDF'):
            raise ValueError(f"Invalid PDF file")
        
        pages = parse(blob, Path(key).suffix.lower())
        parts = [(page, part) for page, text in pages for part in chunks(text)]
        if not parts:
            raise ValueError("Text is not extractable. It needs OCR")
        
        vectors = []
        for i, (page, part) in enumerate(parts):
            vectors.append({'id':f'{document["id"]}:{document["current_version"]}:{i}',
                'values':embed(part),'metadata':{'document_id':str(document['id']),
                'title':document['title'],'page':page,'text':part,
                'owner_sub':document['owner_sub'],'allowed_groups':document['allowed_groups']}})
            
        for i in range(0, len(vectors), 50):
            upsert(document['tenant_id'], vectors[i: i+50])
        
        with connection() as conn:
            conn.execute("UPDATE documents SET status='ready' WHERE id=%s",(document['id'],))
            audit(conn,document['owner_sub'],document['tenant_id'],'ingest_ready',{'document_id':str(doc['id']),'chunks':len(parts)})
        logger.info('Ingested document %s chunks=%d',document['id'],len(parts))
        
    except Exception as e:
        logger.exception(f"Ingestion failed processing key: {key}")
        with connection() as conn:
            conn.execute("UPDATE documents SET status='failed' WHERE id=%s",(document['id'],))
            raise