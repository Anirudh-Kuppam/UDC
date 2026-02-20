from pydantic import BaseModel
from typing import Any, List, Optional

class Metadata(BaseModel):
    total_results: int
    returned_results: int
    data_freshness: str
    data_type: str

class DataResponse(BaseModel):
    data: List[Any]
    metadata: Metadata
    summary: Optional[str] = None
