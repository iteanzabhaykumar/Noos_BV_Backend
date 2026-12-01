from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import List, Optional
import io
import gzip

from app.SERVICES.LogicTwoService import fetch_logic2_final_data,fetch_distinct_needstate_service_catpb_overall
from app.CORE.logger import get_logger

logger = get_logger("LOGIC2_API")

# ==================================================
# ROUTER
# ==================================================
router = APIRouter(
    prefix="/api/logic2/base-data",
    tags=["Logic 2 - Final Data"]
)

# ==================================================
# REQUEST MODELS
# ==================================================
class Logic2Request(BaseModel):
    start_date: str
    end_date: str
    store_levels: List[str]
    stock_type: str
    mclusters: List[str]     
    needstate: List[str]       
    page: Optional[int] = 1
    page_size: Optional[int] = 500


class Logic2DownloadRequest(BaseModel):
    start_date: str
    end_date: str
    store_levels: List[str]
    stock_type: str
    mclusters: List[str]      
    needstate:  List[str]      

# ==================================================
# 1️⃣ PAGINATED API (TABLE VIEW)
# ==================================================
@router.post("")
def get_logic2_data(payload: Logic2Request):
    print("payload==>", payload)
    try:
        if not payload.start_date:
            raise HTTPException(
                status_code=400,
                detail="start date is required"
            )
        if not payload.end_date:
                    raise HTTPException(
                        status_code=400,
                        detail="end date is required"
                    )
        if not payload.store_levels:
                            raise HTTPException(
                                status_code=400,
                                detail="store levels is required"
                            )
        
        if not payload.stock_type:
                    raise HTTPException(
                        status_code=400,
                        detail="stock type is required"
                    )
        if not payload.mclusters:
                            raise HTTPException(
                                status_code=400,
                                detail="mclusters type is required"
                            )
        if not payload.needstate:
                                    raise HTTPException(
                                        status_code=400,
                                        detail="needstate type is required"
                                    )

        df, cluster_bv_summary = fetch_logic2_final_data(
            start_date=payload.start_date,
            end_date=payload.end_date,
            store_levels=payload.store_levels,
            stock_type=payload.stock_type,
            mclusters=payload.mclusters,
            needstate=payload.needstate
        )

        total_rows = df.height

        if total_rows == 0:
            return {
                "total_rows": 0,
                "page": payload.page,
                "page_size": payload.page_size,
                "cluster_bv_summary": [],
                "columns": [],
                "data": []
            }

        if cluster_bv_summary is None:
            raise RuntimeError("Logic-2 summary missing for non-empty data")

        # ---------- PAGINATION ----------
        page = max(payload.page, 1)
        page_size = min(max(payload.page_size, 1), 2000)
        start_idx = (page - 1) * page_size

        page_df = df.slice(start_idx, page_size)

        return {
            "total_rows": total_rows,
            "page": page,
            "page_size": page_size,

            # Returned once per request
            "cluster_bv_summary": cluster_bv_summary.to_dicts(),

            "columns": page_df.columns,
            "data": page_df.to_dicts()
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Logic-2 paginated API failed")
        raise HTTPException(status_code=500, detail=str(e))


# ==================================================
# DOWNLOAD API (FULL DATA)
# ==================================================
def build_logic2_download_filename(payload: Logic2DownloadRequest) -> str:
    stock_type = payload.stock_type.replace("+", "_")
    store_levels = "_".join(payload.store_levels)
    clusters = "_".join(payload.mclusters)
    start_date = payload.start_date
    end_date = payload.end_date

    return (
        f"Logic2_"
        f"{stock_type}_"
        f"{clusters}_"
        f"{store_levels}_"
        f"{start_date}_to_{end_date}.csv.gz"
    )


@router.post("/download")
def download_logic2_data(payload: Logic2DownloadRequest):
    try:
        if not payload.mclusters:
            raise HTTPException(
                status_code=400,
                detail="mcluster is mandatory (PLAIN / STUDDED)"
            )

        df, cluster_bv_summary = fetch_logic2_final_data(
            start_date=payload.start_date,
            end_date=payload.end_date,
            store_levels=payload.store_levels,
            stock_type=payload.stock_type,
            mclusters=payload.mclusters,
            needstate=payload.needstate
        )

        if df.is_empty():
            raise HTTPException(status_code=404, detail="No data found")

        if cluster_bv_summary is None:
            raise RuntimeError("Logic-2 summary missing for non-empty data")

        # ---------- CSV ----------
        csv_buffer = io.StringIO()
        df.write_csv(csv_buffer)

        # ---------- GZIP ----------
        gzip_buffer = io.BytesIO()
        with gzip.GzipFile(fileobj=gzip_buffer, mode="wb") as gz:
            gz.write(csv_buffer.getvalue().encode("utf-8"))

        gzip_buffer.seek(0)

        filename = build_logic2_download_filename(payload)

        return StreamingResponse(
            gzip_buffer,
            media_type="application/gzip",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Cluster-BV-Summary": str(cluster_bv_summary.to_dicts())
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Logic-2 download API failed")
        raise HTTPException(status_code=500, detail=str(e))


# -----------------GET NEEDSTATE LIST------------------------------- 
class Logic2DistinctNeedstateRequest(BaseModel):
    start_date: str
    end_date: str
    store_levels: List[str]
    mclusters: List[str]

@router.post("/distinct-needstates/logic2")
def get_distinct_needstates_logic2(payload: Logic2DistinctNeedstateRequest):
    try:
        needstates = fetch_distinct_needstate_service_catpb_overall(
            start_date=payload.start_date,
            end_date=payload.end_date,
            store_levels=payload.store_levels,
            mclusters=payload.mclusters
        )

        print("payload==>", payload)
        print("needstates==>", needstates)

        # Handle None response
        if needstates is None:
            needstates = []

        # Handle empty response
        if len(needstates) == 0:
            return {
                "status": "success",
                "message": "No needstates found for the given filters.",
                "count": 0,
                "needstates": []
            }

        return {
            "status": "success",
            "message": "Needstates fetched successfully.",
            "count": len(needstates),
            "needstates": needstates
        }

    except HTTPException:
        raise

    except Exception as e:
        logger.exception("Error fetching distinct needstates")

        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch needstates: {str(e)}"
        )

