# Enterprise Knowledge Assistant

Implementation of an AI Knowledge Assistant which accepts the user's question in natural-language and returns the answer based on uploaded documents using different techniques:<br/>
    
* Retrieval-Augmented Generation (RAG)
* Multi-agent orchestration
* Human in the loop review(HITL)
* Safety checks (Guardrails)
* Observability
* Vector Search
* Conversation Memory
* FastAPI backend
* Audit and Feedback


## Technology Stack

| Component  | Technology |
| ------------- | ------------- |
| Backend  | FastAPI, Python  |
| Multi-agent Orchestration  | LangGraph  |
| Database  | PostgreSQL  |
| Vector Database  | Pinecone  |
| Embeddings  | Amazon Bedrock (Titan Text Embeddings)  |
| LLM  | Amazon Bedrock (Nova Lite)  |
| Containerization  | Docker  |
| Image Storage  | Amazon S3  |
| CI/CD  | Github Actions  |
| UI  | Jinja2 + HTML/CSS/JavaScript  |
| Observability  | GlassFlow Rius  |


### Prerequisites

- Docker
- AWS account
	- Bedrock
	- IAM role
	- ECR
	- EC2
	- S3 
- GlassFlow Rius account and API key
- Pinecone account and API key
- PostgreSQL (Render)


### Installation

Create Conda environment, install requirements:
```
python -m venv .venv
source .venv\Scripts\activate
pip install -r requirements.tx
```

Initialize PostgreSQL:
```
python scripts/init_db.py
```

## Run App

Start the FastAPI server:

```
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
 Now, you can access your app using: [http://127.0.0.1:8000/](http://127.0.0.1:8000/) 


## Run with Docker

Build image:

```
docker build -t enterprise-knowledge-assistant:local .
```

Run locally:

```
docker run --rm --name enterprise-knowledge-assistant \
  --env-file .env -p 8000:8000 enterprise-knowledge-assistant:local
```

## API Endpoints

| Service | URL |
| ------------- | ------------- |
| Web application | [http://127.0.0.1/8000/health](http://127.0.0.1/8000/health)
| Health Check (Live) | [http://127.0.0.1/8000/health/live](http://127.0.0.1/8000/health/live)
| Health Check (Ready) | [http://127.0.0.1/8000/health/ready](http://127.0.0.1/8000/health/ready)
| Document Upload | [http://127.0.0.1/8000/api/documents/uploads](http://127.0.0.1/8000/api/documents/uploads)
| Complete Upload & Initiate Processing | [http://127.0.0.1/8000/documents/complete](http://127.0.0.1/8000/documents/complete)
| List Documents | [http://127.0.0.1/8000/api/documents](http://127.0.0.1/8000/api/documents)
| Ask a Question | [http://127.0.0.1/8000/api/chat](http://127.0.0.1/8000/api/chat)
| Retrieve a Chat | [http://127.0.0.1/8000//api/conversations/{conversation_id}/messages](http://127.0.0.1/8000//api/conversations/{conversation_id}/messages)
| Submit a Feedback | [http://127.0.0.1/8000/api/feedback](http://127.0.0.1/8000/api/feedback)
| List Approval Requests | [http://127.0.0.1/8000/api/approvals](http://127.0.0.1/8000/api/approvals)
| Record Approval Decision | [http://127.0.0.1/8000/api/approvals/{approval_id}/decision](http://127.0.0.1/8000/api/approvals/{approval_id}/decision)
| Application Metrics | [http://127.0.0.1/8000/api/admin/metrics](http://127.0.0.1/8000/api/admin/metrics)
| Guardrail Metrics | [http://127.0.0.1/8000/api/admin/guardrails](http://127.0.0.1/8000/api/admin/guardrails)




## Deployment Workflow

CI/CD steps in .github/workflows/cicd.yaml:

1. Trigger on a push to `main`
2. Run linting and tests
3. AWS authentication
4. Build Docker image 
5. Push image to ECR
6. Run the deployment on EC2
7. Pull the image and replace container