# app/Logic/catpblevelcalc.py

from app.db.data_utils import run_duckdb_query


CATPB_SELLTHROUGH_SQL = """
WITH sold AS (
    SELECT
        catpb,
        SUM(sold_qty)   AS catpb_total_sold_qty,
        SUM(sold_wt)    AS catpb_total_sold_wt,
        SUM(sold_value) AS catpb_total_sold_value
    FROM catpb_base
    GROUP BY catpb
),

stock AS (
    SELECT
        c.catpb,
        SUM(f.stock_qty)                 AS catpb_total_stock_qty,
        SUM(f.total_stock_wt)            AS catpb_total_stock_wt,
        SUM(f.total_current_stock_value) AS catpb_total_stock_value
    FROM {fg_table} f
    LEFT JOIN catpb_base c
        ON f.item_code = c.item_code
    GROUP BY c.catpb
)

SELECT
    s.catpb,

    -- ======================
    -- SOLD
    -- ======================
    s.catpb_total_sold_qty,
    s.catpb_total_sold_wt,
    s.catpb_total_sold_value,

    -- ======================
    -- STOCK
    -- ======================
    COALESCE(st.catpb_total_stock_qty, 0)   AS catpb_total_stock_qty,
    COALESCE(st.catpb_total_stock_wt, 0)    AS catpb_total_stock_wt,
    COALESCE(st.catpb_total_stock_value, 0) AS catpb_total_stock_value,

    -- ======================
    -- SELL THROUGH – QTY
    -- ======================
    ROUND(
        CASE
            WHEN (s.catpb_total_sold_qty + COALESCE(st.catpb_total_stock_qty, 0)) = 0 THEN 0
            ELSE s.catpb_total_sold_qty * 1.0
                 / (s.catpb_total_sold_qty + COALESCE(st.catpb_total_stock_qty, 0))
        END,
    4) AS catpb_sellthrough_qty,

    -- ======================
    -- SELL THROUGH – WT
    -- ======================
    ROUND(
        CASE
            WHEN (s.catpb_total_sold_wt + COALESCE(st.catpb_total_stock_wt, 0)) = 0 THEN 0
            ELSE s.catpb_total_sold_wt * 1.0
                 / (s.catpb_total_sold_wt + COALESCE(st.catpb_total_stock_wt, 0))
        END,
    4) AS catpb_sellthrough_wt,

    -- ======================
    -- SELL THROUGH – VALUE
    -- ======================
    ROUND(
        CASE
            WHEN (s.catpb_total_sold_value + COALESCE(st.catpb_total_stock_value, 0)) = 0 THEN 0
            ELSE s.catpb_total_sold_value * 1.0
                 / (s.catpb_total_sold_value + COALESCE(st.catpb_total_stock_value, 0))
        END,
    4) AS catpb_sellthrough_value

FROM sold s
LEFT JOIN stock st
    ON s.catpb = st.catpb
ORDER BY s.catpb;
"""

def run_catpb_sellthrough(con, stock_type: str):
    """
    CATPB-level sell-through.
    Depends on:
    - catpb_base
    - fg_stock
    """

    stock_type = stock_type.lower().strip()

    if stock_type == "frontstock":
        fg_table = "fg_stock"
    elif stock_type in ("front+back", "front+backend"):
        fg_table = "fg_stock"
    else:
        raise ValueError(f"Invalid stockType: {stock_type}")

    sql = CATPB_SELLTHROUGH_SQL.format(fg_table=fg_table)

    return run_duckdb_query(con, sql)


# ----------------STOCK TURN SQL---------------------
from app.db.data_utils import run_duckdb_query




CATPB_STOCKTURN_SQL = """
WITH sold AS (
    SELECT
        catpb,
        SUM(sold_qty)::numeric   AS catpb_total_sold_qty,
        SUM(sold_wt)::numeric    AS catpb_total_sold_wt,
        SUM(sold_value)::numeric AS catpb_total_sold_value
    FROM catpb_base
    GROUP BY catpb
),

inv AS (
    SELECT
        c.catpb,
        SUM(a.avg_inv_qty)::numeric   AS catpb_total_avg_inv_qty,
        SUM(a.avg_inv_wt)::numeric    AS catpb_total_avg_inv_wt,
        SUM(a.avg_inv_value)::numeric AS catpb_total_avg_inv_value
    FROM avg_inventory a
    LEFT JOIN catpb_base c
        ON a.item_code = c.item_code
    GROUP BY c.catpb
)

SELECT
    s.catpb,

    /* ======================
       SOLD TOTALS
       ====================== */
    s.catpb_total_sold_qty,
    s.catpb_total_sold_wt,
    s.catpb_total_sold_value,

    /* ======================
       AVG INVENTORY TOTALS
       ====================== */
    COALESCE(i.catpb_total_avg_inv_qty, 0)   AS catpb_total_avg_inv_qty,
    COALESCE(i.catpb_total_avg_inv_wt, 0)    AS catpb_total_avg_inv_wt,
    COALESCE(i.catpb_total_avg_inv_value, 0) AS catpb_total_avg_inv_value,

    /* ======================
       STOCK TURN – QTY (DAY BASED)
       Excel-safe, ROUND UP
       ====================== */
    COALESCE(
        CEILING(
            (
                ROUND(
                    ((s.catpb_total_sold_qty / {day_count}) * 365),
                    6
                )
                / NULLIF(ROUND(i.catpb_total_avg_inv_qty, 6), 0)
            ) * 100
        ) / 100,
    0) AS catpb_stock_turn_qty,

    /* ======================
       STOCK TURN – WT (DAY BASED)
       ====================== */
    COALESCE(
        CEILING(
            (
                ROUND(
                    ((s.catpb_total_sold_wt / {day_count}) * 365),
                    6
                )
                / NULLIF(ROUND(i.catpb_total_avg_inv_wt, 6), 0)
            ) * 100
        ) / 100,
    0) AS catpb_stock_turn_wt,

    /* ======================
       STOCK TURN – VALUE (DAY BASED)
       ====================== */
    COALESCE(
        CEILING(
            (
                ROUND(
                    ((s.catpb_total_sold_value / {day_count}) * 365),
                    6
                )
                / NULLIF(ROUND(i.catpb_total_avg_inv_value, 6), 0)
            ) * 100
        ) / 100,
    0) AS catpb_stock_turn_value

FROM sold s
LEFT JOIN inv i
    ON s.catpb = i.catpb
ORDER BY s.catpb;
"""

# def run_catpb_stockturn(con):
#     """
#     CATPB-level stock turn.
#     Depends on:
#     - catpb_base
#     - avg_inventory
#     """
#     return run_duckdb_query(con, CATPB_STOCKTURN_SQL)

def run_catpb_stockturn(con, day_count: int):
    """
    CATPB-level stock turn.
    Depends on:
    - catpb_base
    - avg_inventory
    """
    sql = CATPB_STOCKTURN_SQL.format(day_count=day_count)
    return run_duckdb_query(con, sql)

