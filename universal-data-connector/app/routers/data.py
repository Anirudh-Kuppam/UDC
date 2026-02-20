from fastapi import APIRouter, Query, Request, Depends
from slowapi import Limiter
from slowapi.util import get_remote_address
from fastapi.responses import StreamingResponse, FileResponse
from app.connectors.crm_connector import CRMConnector
from app.connectors.support_connector import SupportConnector
from app.connectors.analytics_connector import AnalyticsConnector
from app.services.business_rules import apply_voice_limits
from app.services.voice_optimizer import summarize_if_large
from app.services.data_identifier import identify_data_type
from app.services.cache_service import get_cache, set_cache
from app.services.auth import verify_api_key
from app.models.common import DataResponse, Metadata
from datetime import datetime
import json
import logging
import pandas as pd
import os

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)

logger = logging.getLogger(__name__)


# ==============================
# Helper: JSON Stream Generator
# ==============================
def stream_json(data):
    for item in data:
        yield json.dumps(item) + "\n"


# ==============================
# GET DATA ENDPOINT
# ==============================
@router.get("/data/{source}", response_model=DataResponse)
@limiter.limit("100/minute")
def get_data(
    request: Request,   # ✅ ADD THIS LINE
    source: str,
    limit: int = Query(10),
    api_key: str = Depends(verify_api_key)
):

    connector_map = {
        "crm": CRMConnector(),
        "support": SupportConnector(),
        "analytics": AnalyticsConnector(),
    }

    connector = connector_map.get(source)

    if not connector:
        logger.warning(f"Invalid data source requested: {source}")
        return DataResponse(
            data=[],
            metadata=Metadata(
                total_results=0,
                returned_results=0,
                data_freshness="unknown",
                data_type="unknown"
            ),
            summary="Invalid data source requested"
        )

    # ✅ CHECK CACHE FIRST
    cache_key = f"{source}_{limit}"
    cached = get_cache(cache_key)
    if cached:
        logger.info("Returning cached response")
        return cached

    try:
        logger.info(f"Fetching data from source={source}")
        raw_data = connector.fetch()
        logger.info(f"Fetched {len(raw_data)} records from {source}")

    except Exception as e:
        logger.error(f"Fetch failed for source={source}: {str(e)}")
        return DataResponse(
            data=[],
            metadata=Metadata(
                total_results=0,
                returned_results=0,
                data_freshness="error",
                data_type="unknown"
            ),
            summary="Error fetching data"
        )

    total = len(raw_data)

    # Apply business rules
    filtered = apply_voice_limits(raw_data, limit=limit)

    # Voice optimization
    optimized = summarize_if_large(filtered)

    # Identify data type
    data_type = identify_data_type(raw_data)

    metadata = Metadata(
        total_results=total,
        returned_results=len(optimized),
        data_freshness=f"Data as of {datetime.utcnow().isoformat()}",
        data_type=data_type
    )

    summary = f"{total} records found. Showing {len(optimized)} results."

    response = DataResponse(
        data=optimized,
        metadata=metadata,
        summary=summary
    )

    # ✅ SAVE TO CACHE
    set_cache(cache_key, response.dict(), expire=60)

    return response


# ==============================
# STREAM DATA ENDPOINT
# ==============================
@router.get("/data-stream/{source}")
@limiter.limit("50/minute")
def stream_data(
    source: str,
    request: Request,
    api_key: str = Depends(verify_api_key)
):

    connector_map = {
        "crm": CRMConnector(),
        "support": SupportConnector(),
        "analytics": AnalyticsConnector(),
    }

    connector = connector_map.get(source)

    if not connector:
        return {"error": "Invalid source"}

    raw_data = connector.fetch()

    return StreamingResponse(
        stream_json(raw_data),
        media_type="application/json"
    )


# ==============================
# EXPORT DATA (CSV / EXCEL)
# ==============================
@router.get("/export/{source}")
def export_data(
    source: str,
    format: str = Query("csv", description="csv or excel"),
    api_key: str = Depends(verify_api_key)
):

    connector_map = {
        "crm": CRMConnector(),
        "support": SupportConnector(),
        "analytics": AnalyticsConnector(),
    }

    connector = connector_map.get(source)

    if not connector:
        return {"error": "Invalid source"}

    try:
        raw_data = connector.fetch()
    except Exception as e:
        logger.error(f"Export failed for source={source}: {str(e)}")
        return {"error": "Failed to fetch data"}

    df = pd.DataFrame(raw_data)

    # Ensure exports folder exists
    os.makedirs("exports", exist_ok=True)

    if format == "csv":
        file_path = f"exports/{source}_export.csv"
        df.to_csv(file_path, index=False)

    elif format == "excel":
        file_path = f"exports/{source}_export.xlsx"
        df.to_excel(file_path, index=False)

    else:
        return {"error": "Invalid format. Use 'csv' or 'excel'."}

    return FileResponse(
        path=file_path,
        filename=os.path.basename(file_path),
        media_type="application/octet-stream"
    )