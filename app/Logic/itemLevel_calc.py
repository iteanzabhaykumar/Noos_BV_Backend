# app/Logic/itemLevel_calc.py
from app.db.data_utils import run_duckdb_query

SELLTHROUGH_SQL = """
SELECT
    b.item_code,
    b.catpb,
    LOWER(b.mcluster) AS mcluster,

    /* Sold metrics */
    COALESCE(b.sold_qty, 0) AS sold_qty,
    COALESCE(b.sold_wt, 0) AS sold_wt,
    COALESCE(b.sold_value, 0) AS sold_value,

    /* FG metrics */
    COALESCE(f.stock_qty, 0) AS stock_qty,
    COALESCE(f.total_stock_wt, 0) AS total_stock_wt,
    COALESCE(f.total_current_stock_value, 0) AS total_current_stock_value,

    /* =========================
       SELL THROUGH – QUANTITY
       ========================= */
    COALESCE(
        ROUND(
            CASE
                WHEN COALESCE(f.stock_qty, 0) + COALESCE(b.sold_qty, 0) = 0 THEN 0
                ELSE COALESCE(b.sold_qty, 0) * 1.0 /
                     (COALESCE(f.stock_qty, 0) + COALESCE(b.sold_qty, 0))
            END,
        4),
    0) AS sellthrough_qty,

    /* =========================
       SELL THROUGH – WEIGHT
       ========================= */
    COALESCE(
        ROUND(
            CASE
                WHEN COALESCE(f.total_stock_wt, 0) + COALESCE(b.sold_wt, 0) = 0 THEN 0
                ELSE COALESCE(b.sold_wt, 0) * 1.0 /
                     (COALESCE(f.total_stock_wt, 0) + COALESCE(b.sold_wt, 0))
            END,
        4),
    0) AS sellthrough_wt,

    /* =========================
       SELL THROUGH – VALUE
       ========================= */
    COALESCE(
        ROUND(
            CASE
                WHEN COALESCE(f.total_current_stock_value, 0) + COALESCE(b.sold_value, 0) = 0 THEN 0
                ELSE COALESCE(b.sold_value, 0) * 1.0 /
                     (COALESCE(f.total_current_stock_value, 0) + COALESCE(b.sold_value, 0))
            END,
        4),
    0) AS sellthrough_value

FROM base_data b
LEFT JOIN fg_stock f
  ON b.item_code = f.item_code
 AND LOWER(b.mcluster) = LOWER(f.mcluster);

"""


def run_sellthrough(con):
    """
    Executes item-level sell-through calculation in DuckDB.
    Fast: single join, no nested aggregation.
    """
    return run_duckdb_query(con, SELLTHROUGH_SQL)


# app/Logic/itemLevel_calc.py  (PART 2 – STOCK TURN)
 

# STOCKTURN_SQL = """
# SELECT
#     s.item_code,
#     s.catpb,
#     s.mcluster,

#     /* ======================
#        SOLD METRICS
#        ====================== */
#     COALESCE(s.sold_qty, 0)   AS sold_qty,
#     COALESCE(s.sold_wt, 0)    AS sold_wt,
#     COALESCE(s.sold_value, 0) AS sold_value,

#     /* ======================
#        CURRENT STOCK METRICS
#        ====================== */
#     COALESCE(s.stock_qty, 0)                  AS stock_qty,
#     COALESCE(s.total_stock_wt, 0)             AS total_stock_wt,
#     COALESCE(s.total_current_stock_value, 0)  AS total_current_stock_value,

#     /* ======================
#        AVG INVENTORY (MONTHLY)
#        ====================== */
#     CAST(CEIL(COALESCE(a.avg_inv_qty, 0)) AS BIGINT) AS avg_inv_qty,
#     ROUND(COALESCE(a.avg_inv_wt, 0), 4)              AS avg_inv_wt,
#     ROUND(COALESCE(a.avg_inv_value, 0), 4)           AS avg_inv_value,

#     /* ======================
#        STOCK TURN – QTY (DAY BASED)
#        ====================== */
#     COALESCE(
#         ROUND(
#             ((COALESCE(s.sold_qty, 0) / {day_count}) * 365.0) /
#             NULLIF(CAST(CEIL(COALESCE(a.avg_inv_qty, 0)) AS BIGINT), 0),
#         4),
#     0) AS stock_turn_qty,

#     /* ======================
#        STOCK TURN – WT (DAY BASED)
#        ====================== */
#     COALESCE(
#         ROUND(
#             ((COALESCE(s.sold_wt, 0) / {day_count}) * 365.0) /
#             NULLIF(COALESCE(a.avg_inv_wt, 0), 0),
#         4),
#     0) AS stock_turn_wt,

#     /* ======================
#        STOCK TURN – VALUE (DAY BASED)
#        ====================== */
#     COALESCE(
#         ROUND(
#             ((COALESCE(s.sold_value, 0) / {day_count}) * 365.0) /
#             NULLIF(COALESCE(a.avg_inv_value, 0), 0),
#         4),
#     0) AS stock_turn_value

# FROM sellthrough_df s
# LEFT JOIN avg_inventory a
#   ON s.item_code = a.item_code
#  AND s.mcluster = LOWER(a.mcluster);
# """

STOCKTURN_SQL = """
SELECT
    s.item_code,
    s.catpb,
    s.mcluster,

    /* ======================
       SOLD METRICS
       ====================== */
    COALESCE(s.sold_qty, 0)::numeric   AS sold_qty,
    COALESCE(s.sold_wt, 0)::numeric    AS sold_wt,
    COALESCE(s.sold_value, 0)::numeric AS sold_value,

    /* ======================
       CURRENT STOCK METRICS
       ====================== */
    COALESCE(s.stock_qty, 0)::numeric                 AS stock_qty,
    COALESCE(s.total_stock_wt, 0)::numeric            AS total_stock_wt,
    COALESCE(s.total_current_stock_value, 0)::numeric AS total_current_stock_value,

    /* ======================
       AVG INVENTORY (MONTHLY)
       Excel-aligned
       ====================== */
    CAST(CEILING(COALESCE(a.avg_inv_qty, 0)::numeric) AS BIGINT) AS avg_inv_qty,
    ROUND(COALESCE(a.avg_inv_wt, 0)::numeric, 4)              AS avg_inv_wt,
    ROUND(COALESCE(a.avg_inv_value, 0)::numeric, 4)           AS avg_inv_value,

    /* ======================
       STOCK TURN – QTY (DAY BASED)
       Excel-safe, ROUND UP
       ====================== */
    COALESCE(
        CEILING(
            (
                ROUND(
                    ((COALESCE(s.sold_qty, 0)::numeric / {day_count}) * 365),
                    6
                )
                / NULLIF(
                    ROUND(
                        CAST(CEILING(COALESCE(a.avg_inv_qty, 0)::numeric) AS numeric),
                        6
                    ),
                    0
                )
            ) * 100
        ) / 100,
    0) AS stock_turn_qty,

    /* ======================
       STOCK TURN – WT (DAY BASED)
       ====================== */
    COALESCE(
        CEILING(
            (
                ROUND(
                    ((COALESCE(s.sold_wt, 0)::numeric / {day_count}) * 365),
                    6
                )
                / NULLIF(ROUND(COALESCE(a.avg_inv_wt, 0)::numeric, 6), 0)
            ) * 100
        ) / 100,
    0) AS stock_turn_wt,

    /* ======================
       STOCK TURN – VALUE (DAY BASED)
       ====================== */
    COALESCE(
        CEILING(
            (
                ROUND(
                    ((COALESCE(s.sold_value, 0)::numeric / {day_count}) * 365),
                    6
                )
                / NULLIF(ROUND(COALESCE(a.avg_inv_value, 0)::numeric, 6), 0)
            ) * 100
        ) / 100,
    0) AS stock_turn_value

FROM sellthrough_df s
LEFT JOIN avg_inventory a
  ON s.item_code = a.item_code
 AND s.mcluster = LOWER(a.mcluster);
"""


# def run_stockturn(con):
#     """
#     Executes stock turn calculation.
#     Depends on:
#     - sellthrough_df
#     - avg_inventory
#     """
#     return run_duckdb_query(con, STOCKTURN_SQL)

def run_stockturn(con, day_count: int):
    sql = STOCKTURN_SQL.format(day_count=day_count)
    return run_duckdb_query(con, sql)

