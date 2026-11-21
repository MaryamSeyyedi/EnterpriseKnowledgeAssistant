import re
import uuid
from pathlib import Path

from pydantic import BaseModel, Field

from fastapi import FastAPI, Depends, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from src.enterpriseknowledgeassistant.observability import initialize
from src.enterpriseknowledgeassistant.demo_context import get_principal, Principal
from src.enterpriseknowledgeassistant.aws import get_client
from src.enterpriseknowledgeassistant.config import get_settings
from src.enterpriseknowledgeassistant.db import connection, audit
from src.enterpriseknowledgeassistant.rag import chat
from src.enterpriseknowledgeassistant.guardrails import check_input, classify_input
from src.enterpriseknowledgeassistant.memory import list_messages, save_turn, history
from worker.ingest import process_s3_key


BASE_PATH = Path(__file__).resolve().parent
app = FastAPI(title="Enterprise Knowledge Assistant", docs_url='/api/docs')
app.mount('/static', StaticFiles(directory=BASE_PATH/'static'), name='static')
templates = Jinja2Templates(directory=BASE_PATH/'templates')


class Upload(BaseModel):
    
    filename: str = Field(min_length=1, max_length=180)
    
class Ask(BaseModel):
    
    question: str = Field(min_length=3, max_length=2000)
    conversation_id: uuid.UUID | None = None
    
class Feedback(BaseModel):
    
    document_id: str | None = None
    rating: int = Field(le=1, ge=-1)
    note: str = Field(default='', max_length=500)
    
class CompleteUpload(BaseModel):
    
    document_id: uuid.UUID   
    
class ApprovalDecision(BaseModel):
    
    approve: bool 

    
@app.get('/', response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(
        'index.html',
        {
            'request': request,
            'region': get_settings().aws_region,
            'mode': 'single-workspace demo'
        }
    )
    
    
@app.get('/health/live')
def live():
    return {'status': 'alive'}


@app.get('/health/ready')
def ready():
    try:
        with connection() as conn:
            conn.execute('SELECT 1').fetchone()
            return {'status':'ready'}
    except Exception as e:
        raise HTTPException(503, 'Database unavailable') from e
    

@app.post('/api/documents/uploads')
def create_upload(body: Upload, principal: Principal=Depends(get_principal)):
    
    suffix = Path(body.filename).suffix.lower()
    if suffix not in {'.pdf', '.docx', '.txt', '.md'}:
        raise HTTPException(400, 'Allowed file formats: PDF, DOCX, TXT, MD')
    doc_id = str(uuid.uuid4())
    key = f'tenants/{principal.tenant}/incoming/{doc_id}/v1{suffix}'
    with connection() as conn:
        conn.execute("""INSERT INTO documents(id,tenant_id,title,owner_sub,allowed_groups,s3_key,status,current_version)
                        VALUES (%s,%s,%s,%s,%s,%s,'pending',1)""",
                        (doc_id, principal.tenant, body.filename, principal.subject,["workspace"], key))
        audit(conn, principal.subject, principal.tenant, 'upload_requested',{'document_id':doc_id})
        
    url=get_client('s3').generate_presigned_url('put_object', Params={'Bucket':get_settings().s3_bucket,
        'Key':key, 'ContentType':'application/octet-stream'}, ExpiresIn=300)
    return {'document_id':doc_id, 'upload_url':url, 'headers':{'Content-Type':'application/octet-stream'}}
   
   
@app.post('/api/documents/complete')
def complete_upload(body: CompleteUpload, principal: Principal=Depends(get_principal)):
    
    with connection() as conn:
        row=conn.execute("""SELECT s3_key,status FROM documents WHERE id=%s AND tenant_id=%s""",
                         (body.document_id, principal.tenant)).fetchone()
        
    if not row:
        raise HTTPException(404, 'Document not found')
    if row['status'] == 'ready':
        return {'status': ready}
    if row['status'] == 'processing':
        raise HTTPException(409, 'Already processing')
    try:
        process_s3_key(key=row['s3_key'])
    except Exception as e:
        raise HTTPException(502, "Ingestion failed") from e
    
    return {'status':'ready'}


@app.post('/api/documents')
def documents(principal: Principal=Depends(get_principal)):
    
    with connection() as conn:
        rows = conn.execute("""SELECT id,title,status,current_version,created_at,allowed_groups FROM documents
            WHERE tenant_id=%s AND (allowed_groups && %s::text[] OR owner_sub=%s)
            ORDER BY created_at DESC LIMIT 100""",(principal.tenant, list(principal.groups), principal.subject)).fetchall()
        
        return {'documents': rows}
    
    
@app.post('/api/chat')
def ask(body: Ask, principal: Principal=Depends(get_principal)):
    
    reason = classify_input(body.question)
    if reason:
        with connection() as conn:
            audit(conn, principal.subject, principal.tenant, 'guardrail_input_blocked', {'reason': reason})
        raise HTTPException(400, f'Input guardrail blocked the request: {reason}')
    if get_settings().hitl_enabled and any (x in body.question.lower() for x in ('delete','export','send to','update policy')):
        with connection() as conn:
            row = conn.execute('INSERT INTO approvals(tenant_id,requester,question,status) VALUES (%s,%s,%s,%s) RETURNING id',(principal.tenant, principal.subject, body.question,'pending')).fetchone()
            audit(conn, principal.subject, principal.tenant,'approval_requested',{'id':str(row['id'])})
        return {'answer': 'The request needs adminstrator approval. Open the Approvals tab to review it', 'sources':[], 'status': 'pending_approval', 'approval_id': str(row['id'])}
    conversation_id = body.conversation_id or uuid.uuid4()
    prior = history(principal.tenant, conversation_id)
    result = chat(principal, body.question, prior)
    save_turn(principal.tenant, conversation_id, body.question, result['answer'])
    if result.get('answer') == 'response was blocked by sensitive-data output guardrail':
        with connection() as conn:
            audit(conn, principal.subject, principal.tenant, 'guardrail_output_blocked', {'conversation_id': str(conversation_id)})
        result['status'] = 'guardrail_blocked'
        result['sources'] = []
    return {**result, 'conversation_id': str(conversation_id)}


@app.get('/api/conversations/{conversation_id}/messages')
def conversation_messages(conversation_id:uuid.UUID, principal: Principal=Depends(get_principal)):
    return {
        'conversation_id': str(conversation_id),
        'messages': list_messages(principal.tenant, conversation_id)
    }
    
@app.post('/api/feedback')
def feedback(body: Feedback, principal: Principal=Depends(get_principal)):
    with connection() as conn:
        conn.execute('INSERT INTO feedback(tenant_id,actor,rating,note) VALUES (%s,%s,%s,%s)',
                     (principal.tenant, principal.subject, body.rating, body.note))
        return {'saved': True}
    
@app.get('/api/metrics')
def metrics(principal: Principal=Depends(get_principal)):
    with connection() as conn:
        docs = conn.execute('SELECT status,count(*) AS total FROM documents WHERE tenant_id=%s GROUP BY status',(principal.tenant,)).fetchall()
        feedback = conn.execute('SELECT rating,count(*) AS total FROM feedback WHERE tenant_id=%s GROUP BY rating',(principal.tenant,)).fetchall()
    return {'documents':docs,'feedback':feedback}


@app.get('/api/approvals')
def list_approvals(principal: Principal=Depends(get_principal)):
    if not principal.admin:
        raise HTTPException(403, "Admin only")
    with connection() as conn:
        rows = conn.execute('SELECT id,requester,question,status,reviewer,created_at,reviewed_at FROM approvals WHERE tenant_id=%s ORDER_BY created_at DESC LIMIT 100', (principal.tenant)).fetchall()
    return {'approvals': rows}


@app.post('/api/approvals/{approval_id}/decision')
def decide(approval_id: uuid.UUID, body: ApprovalDecision, principal: Principal=Depends(get_principal))
        if not principal.admin:
            raise HTTPException(403, 'Admin only')
        with connection() as conn:
            row = conn.execute("UPDATE approvals SET status=%s,reviewer=%s,reviewed_at=now() WHERE id=%s AND tenant_id=%s AND status='pending' RETURNING id", ('approved' if body.approve else 'rejected', principal.subject, approval_id, principal.tenant)).fetchone()
            if not row:
                raise HTTPException(404, 'pending approval not found')
            audit(conn, principal.subject, principal.tenant, 'approval_decided', {'id': str(approval_id), 'approved': body.approve})
        return {'status': 'approved' if body.approve else 'rejected', 'executed': False}
    
    
@app.get('/api/admin/guardrails')
def guardrail_metrics(principal: Principal=Depends(get_principal)):
    if not principal.admin:
        raise HTTPException(403, 'Admin only')
    with connection() as conn:
        rows = conn.execute("""SELECT action,count(*) AS total FROM audit_events
                            WHERE tenant_id=%s AND action IN ('guardrail_input_blocked','guardrail_output_blocked') GROUP BY action ORDER BY action""", (principal.tenant, )).fetchall()
    return {'events': rows, 'mode': 'deterministic_demo', 'managed_bedrock_guardrails': False}
            