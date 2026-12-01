from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import List, Optional
import io
import gzip

from app.SERVICES.base_data_service import fetch_base_with_classification,fetch_distinct_needstate_service

# -------------------------------------------------
# Router
# -------------------------------------------------
router = APIRouter(
    prefix="/api/base-data",   
    tags=["Base Data"]
)

# -------------------------------------------------
# Request Model
# -------------------------------------------------
class BaseDataRequest(BaseModel):
    cluster: str
    start_date: str
    end_date: str
    stockType: str
    store_levels: List[str]
    needstate: List[str]
    # Pagination (used only for table API)
    page: Optional[int] = 1
    page_size: Optional[int] = 500

# This is for NeedState
class DistinctNeedstateRequest(BaseModel):
    cluster: str
    start_date: str
    end_date: str
    store_levels: List[str]

# -------------------------------------------------
# 1️⃣ PAGINATED DATA API (NO SLASH)
# -------------------------------------------------
@router.post("")
async def fetch_base_data(payload: BaseDataRequest):
    try:
        df, summary = fetch_base_with_classification(
            start_date=payload.start_date,
            end_date=payload.end_date,
            store_levels=payload.store_levels,
            cluster=payload.cluster,
            stock_type=payload.stockType,
            needstate=payload.needstate
        )

        total_rows = df.height

        if total_rows == 0:
            return {
                "summary": summary,
                "total_rows": 0,
                "page": payload.page,
                "page_size": payload.page_size,
                "columns": [],
                "data": []
            }

        page = max(payload.page or 1, 1)
        page_size = max(payload.page_size or 1, 1)
        start_idx = (page - 1) * page_size

        page_df = df.slice(start_idx, page_size)

        return {
            "summary": summary,
            "total_rows": total_rows,
            "page": page,
            "page_size": page_size,
            "columns": page_df.columns,
            "data": page_df.to_dicts()
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# -------------------------------------------------
# 2️⃣ DOWNLOAD API (NO SLASH)
# -------------------------------------------------
def build_download_filename(payload: BaseDataRequest) -> str:
    cluster = payload.cluster.upper()
    stock_type = payload.stockType.replace("+", "_")
    store_levels = "_".join(payload.store_levels)
    start_date = payload.start_date
    end_date = payload.end_date

    return (
        f"Noos_BV_"
        f"{cluster}_"
        f"{stock_type}_"
        f"{store_levels}_"
        f"{start_date}_to_{end_date}.csv.gz"
    )

@router.post("/download")
async def download_base_data(payload: BaseDataRequest):
    try:
        df, _ = fetch_base_with_classification(
            start_date=payload.start_date,
            end_date=payload.end_date,
            store_levels=payload.store_levels,
            cluster=payload.cluster,
            stock_type=payload.stockType,
            needstate=payload.needstate
        )

        if df.is_empty():
            raise HTTPException(status_code=404, detail="No data found")

        csv_buffer = io.StringIO()
        df.write_csv(csv_buffer)

        gzip_buffer = io.BytesIO()
        with gzip.GzipFile(fileobj=gzip_buffer, mode="wb") as gz:
            gz.write(csv_buffer.getvalue().encode("utf-8"))

        gzip_buffer.seek(0)

        return StreamingResponse(
            gzip_buffer,
            media_type="application/gzip",
            headers={
                "Content-Disposition": f'attachment; filename="{build_download_filename(payload)}"'
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    

@router.post("/distinct-needstates")
def get_distinct_needstates(payload: DistinctNeedstateRequest):

    needstates = fetch_distinct_needstate_service(
        start_date=payload.start_date,
        end_date=payload.end_date,
        store_levels=payload.store_levels,
        cluster=payload.cluster,
    )

    return {
        "count": len(needstates),
        "needstates": needstates
    }
