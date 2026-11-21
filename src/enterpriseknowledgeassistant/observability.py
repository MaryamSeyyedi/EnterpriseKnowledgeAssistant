import os
import logging
from dotenv import load_dotenv
from functools import wraps


load_dotenv()
logger = logging.getLogger(__name__)

def initialize():
    
    if not os.getenv("RIUS_API_KEY") or os.getenv("RIUS_DISABLED", "false").lower():
        logger.info(f"Rius observability disabled")
        return
    try:
        import rius
        rius.init(
            service_name=os.getenv("RIUS_SERVICE_NAME", "enterprise-knowledge-assistant"),
            capture_content=False
        )
        logger.info(f"Rius observability enabled")
    except Exception as e:
        logger.exception(f"Rius initialization failed; application will continue without it")
        

def trace(name):
    
    def decorate(fn):
        try:
            import rius
            return rius.observe(
                name=name,
                capture_input=False,
                capture_output=False
            )(fn)
        except ImportError:
            return fn
    return decorate