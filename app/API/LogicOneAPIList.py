# app/API/LogicOneAPIList.py

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import List, Optional, Dict
import uuid
import io
import gzip
import polars as pl

from app.SERVICES.base_data_service import fetch_base_with_classification
from app.db.data_utils import create_duckdb_session_polars, run_duckdb_query

# =====================================================
# Router
# =====================================================
router = APIRouter(
    prefix="/api/base-data/logic-one",
    tags=["Logic One – Base Data"]
)

# =====================================================
# In-memory Cache (Redis-ready)
# =====================================================
BASE_DATA_CACHE: Dict[str, pl.DataFrame] = {}

# =====================================================
# Request Models
# =====================================================
class GenerateRequest(BaseModel):
    cluster: str
    start_date: str
    end_date: str
    stockType: str
    store_levels: List[str]


class PageRequest(BaseModel):
    request_id: str
    page: int = 1
    page_size: int = 500


class FilterRequest(PageRequest):
    cluster: str

    # ---- Sellthrough ----
    min_sellthrough_value: Optional[float] = None   # STUDDED
    min_sellthrough_wt: Optional[float] = None      # PLAIN
    min_sellthrough_qty: Optional[float] = None

    # ---- Stock Turn ----
    min_stockturn_value: Optional[float] = None     # STUDDED
    min_stockturn_wt: Optional[float] = None        # PLAIN
    min_stockturn_qty: Optional[float] = None

    # ---- Counts ----
    min_btq: Optional[int] = None
    min_regions: Optional[int] = None

# =====================================================
# Filter Builder (Cluster-aware)
# =====================================================
def build_cluster_filters(payload: FilterRequest) -> List[str]:
    cluster = payload.cluster.lower()
    conditions = []

    # ---------- STUDDED ----------
    if cluster == "studded":
        if payload.min_sellthrough_value is not None:
            conditions.append(f"sellthrough_value >= {payload.min_sellthrough_value}")
        if payload.min_sellthrough_qty is not None:
            conditions.append(f"sellthrough_qty >= {payload.min_sellthrough_qty}")
        if payload.min_stockturn_value is not None:
            conditions.append(f"stock_turn_value >= {payload.min_stockturn_value}")
        if payload.min_stockturn_qty is not None:
            conditions.append(f"stock_turn_qty >= {payload.min_stockturn_qty}")

    # ---------- PLAIN ----------
    elif cluster == "plain":
        if payload.min_sellthrough_wt is not None:
            conditions.append(f"sellthrough_wt >= {payload.min_sellthrough_wt}")
        if payload.min_sellthrough_qty is not None:
            conditions.append(f"sellthrough_qty >= {payload.min_sellthrough_qty}")
        if payload.min_stockturn_wt is not None:
            conditions.append(f"stock_turn_wt >= {payload.min_stockturn_wt}")
        if payload.min_stockturn_qty is not None:
            conditions.append(f"stock_turn_qty >= {payload.min_stockturn_qty}")

    else:
        raise HTTPException(status_code=400, detail=f"Invalid cluster: {payload.cluster}")

    # ---------- COMMON ----------
    if payload.min_btq is not None:
        conditions.append(f"count_loccode >= {payload.min_btq}")

    if payload.min_regions is not None:
        conditions.append(f"count_region >= {payload.min_regions}")

    return conditions

# =====================================================
# 1️⃣ GENERATE (Heavy – runs once)
# =====================================================
@router.post("/generate")
async def generate_base_data(payload: GenerateRequest):
    df = fetch_base_with_classification(
        start_date=payload.start_date,
        end_date=payload.end_date,
        store_levels=payload.store_levels,
        cluster=payload.cluster,
        stock_type=payload.stockType
    )

    if df.is_empty():
        return {
            "request_id": None,
            "total_rows": 0,
            "columns": []
        }

    request_id = uuid.uuid4().hex
    BASE_DATA_CACHE[request_id] = df

    return {
        "request_id": request_id,
        "total_rows": df.height,
        "columns": df.columns
    }

# =====================================================
# 2️⃣ PAGE (Pagination without filters)
# =====================================================
@router.post("/page")
async def get_page(payload: PageRequest):
    df = BASE_DATA_CACHE.get(payload.request_id)
    if df is None:
        raise HTTPException(status_code=404, detail="Invalid or expired request_id")

    page = max(payload.page, 1)
    page_size = max(payload.page_size, 1)
    offset = (page - 1) * page_size

    page_df = df.slice(offset, page_size)

    return {
        "total_rows": df.height,
        "page": page,
        "page_size": page_size,
        "columns": page_df.columns,
        "data": page_df.to_dicts()
    }

# =====================================================
# 3️⃣ FILTER + PAGINATION (Post-generation)
# =====================================================
@router.post("/filter")
async def filter_base_data(payload: FilterRequest):
    df = BASE_DATA_CACHE.get(payload.request_id)
    if df is None:
        raise HTTPException(status_code=404, detail="Invalid or expired request_id")

    con = create_duckdb_session_polars(df)

    conditions = build_cluster_filters(payload)
    where_sql = " AND ".join(conditions)
    where_sql = f"WHERE {where_sql}" if where_sql else ""

    page = max(payload.page, 1)
    page_size = max(payload.page_size, 1)
    offset = (page - 1) * page_size

    data_sql = f"""
        SELECT *
        FROM base_data
        {where_sql}
        LIMIT {page_size}
        OFFSET {offset}
    """

    count_sql = f"""
        SELECT COUNT(*) AS cnt
        FROM base_data
        {where_sql}
    """

    page_df = run_duckdb_query(con, data_sql)
    total_rows = run_duckdb_query(con, count_sql)["cnt"][0]

    return {
        "total_rows": total_rows,
        "page": page,
        "page_size": page_size,
        "columns": page_df.columns,
        "data": page_df.to_dicts()
    }

# =====================================================
# 4️⃣ FILTERED DOWNLOAD (Optional – remove if not needed)
# =====================================================
@router.post("/filter/download")
async def download_filtered_data(payload: FilterRequest):
    df = BASE_DATA_CACHE.get(payload.request_id)
    if df is None:
        raise HTTPException(status_code=404, detail="Invalid or expired request_id")

    con = create_duckdb_session_polars(df)

    conditions = build_cluster_filters(payload)
    where_sql = " AND ".join(conditions)
    where_sql = f"WHERE {where_sql}" if where_sql else ""

    final_sql = f"""
        SELECT *
        FROM base_data
        {where_sql}
    """

    final_df = run_duckdb_query(con, final_sql)

    if final_df.is_empty():
        raise HTTPException(status_code=404, detail="No data after filters")

    csv_buf = io.StringIO()
    final_df.write_csv(csv_buf)

    gz_buf = io.BytesIO()
    with gzip.GzipFile(fileobj=gz_buf, mode="wb") as gz:
        gz.write(csv_buf.getvalue().encode("utf-8"))

    gz_buf.seek(0)

    return StreamingResponse(
        gz_buf,
        media_type="application/gzip",
        headers={
            "Content-Disposition": "attachment; filename=Noos_BV_Filtered_Data.csv.gz"
        }
    )
