from typing import List, Dict, Optional
from app.config import settings

def apply_voice_limits(data: List[Dict], limit: Optional[int] = None) -> List[Dict]:
    effective_limit = limit or settings.MAX_RESULTS
    return data[:effective_limit]
