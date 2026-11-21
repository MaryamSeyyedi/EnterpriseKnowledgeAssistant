import logging
import time
from functools import lru_cache
from pinecone import Pinecone, ServerlessSpec

from src.enterpriseknowledgeassistant.config import get_settings
from src.enterpriseknowledgeassistant.observability import trace


logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def index():
    
    settings = get_settings()
    if not settings.pinecone_api_key:
        raise RuntimeError(f"Please set PINECONE_API_KEY in .env")
    if not settings.pinecone_index_name:
        raise RuntimeError(f"Please set PINECONE_INDEX_NAME in .env")
    pinecone_client = Pinecone(api_key=settings.pinecone_api_key)
    pinecone_index_name = settings.pinecone_index_name
    
    try:
        info = pinecone_client.describe_index(pinecone_index_name)
    except Exception as e:
        if getattr(e, 'status', None) != 404:
            raise
        
        logger.info(f"Creating pinecone index {pinecone_index_name} with {settings.embedding_dim} embedding dimension and cosine metric")
        try:
            pinecone_client.create_index(
                name=pinecone_index_name,
                dimension=settings.embedding_dim,
                metric='cosine',
                spec=ServerlessSpec(cloud=settings.pinecone_cloud, region=settings.pinecone_region)
            )
        except Exception as creation_e:
            if getattr(creation_e, 'status', None) != 409:
                raise
        
        info = pinecone_client.describe_index(pinecone_index_name)
    
    if int(info.dimension) != settings.embedding_dim:
        raise ValueError(f'Pinecone index {pinecone_index_name} dimension={info.dimension}, expected {settings.embed_dim}. '
                         'Use a different index name or matching EMBED_DIM.')
    if str(info.metric).lower() != 'cosine':
         raise ValueError(f'Pinecone index {pinecone_index_name} must use cosine metric, got {info.metric}')
    
    deadline = time.monotonic() + settings.pinecone_ready_timeout
    while not pinecone_client.describe_index(pinecone_index_name).status['ready']:
        if time.monotonic() >= deadline:
            raise TimeoutError(f'Pinecone index {pinecone_index_name} was not ready within {settings.pinecone_ready_timeout}s')
        time.sleep(3)
    logger.info(f"{pinecone_index_name} index is ready.")
    return pinecone_client.Index(pinecone_index_name)

def namespace(tenant):
    
    return 'tenant-' + tenant


@trace("upsert")
def upsert(tenant, records):
    return index().upsert(
        vectors=records,
        namespace=namespace(tenant)
    )
    
@trace("serach")
def search(tenant, vector, groups, owner, limit=5):
    
    search_filter = {'$or': [{'allowed_groups': {'$in': list(groups)}},
                   {'owner_sub': {'$eq': owner}}]}
    
    result = index().query(
        vector=vector,
        top_k=limit,
        include_metadata=True,
        namespace=namespace(tenant),
        filter=search_filter
    )
    
    return [
        {
            "id": match.id,
            "score": match.score,
            "metadata": match.metadata or {}
        }
        for match in result.matches
    ]
    

def delete_document(tenant, ids):
    
    if ids:
        index().delete(
            ids=ids,
            namespace=namespace(tenant)
        )