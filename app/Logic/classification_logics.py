from app.db.data_utils import run_duckdb_query


# =====================================================
# PLAIN CLUSTER CLASSIFICATION (SOLD_WT + SOLD_QTY)
# =====================================================
# PLAIN_SQL_CLASS = """
# WITH base AS (
#     SELECT 
#         item_code,
#         mcluster,
#         cfa,
#         sold_qty AS qty,
#         sold_wt  AS wt
#     FROM base_data
#     WHERE LOWER(mcluster) = 'plain'
# ),

# totals AS MATERIALIZED (
#     SELECT 
#         SUM(wt)::numeric  AS total_wt,
#         SUM(qty)::numeric AS total_qty
#     FROM base
# ),

# wt_classified AS (
#     SELECT
#         b.item_code,
#         b.mcluster,
#         b.cfa,
#         b.qty,
#         b.wt,

#         /* WT SHARE */
#         ROUND((b.wt / t.total_wt) * 100, 4) AS wt_share_perc,

#         /* CUM WT SHARE */
#         ROUND(
#             SUM((b.wt / t.total_wt) * 100)
#             OVER (ORDER BY b.wt DESC),
#         4) AS cum_wt_share_perc,

#         CASE
#             WHEN SUM((b.wt / t.total_wt) * 100)
#                  OVER (ORDER BY b.wt DESC) <= 60 THEN 'A'
#             WHEN SUM((b.wt / t.total_wt) * 100)
#                  OVER (ORDER BY b.wt DESC) <= 90 THEN 'B'
#             ELSE 'C'
#         END AS wt_class
#     FROM base b
#     CROSS JOIN totals t
# ),

# qty_classified AS (
#     SELECT
#         b.item_code,

#         /* QTY SHARE */
#         ROUND((b.qty / t.total_qty) * 100, 4) AS qty_share_perc,

#         /* CUM QTY SHARE */
#         ROUND(
#             SUM((b.qty / t.total_qty) * 100)
#             OVER (ORDER BY b.qty DESC),
#         4) AS cum_qty_share_perc,

#         CASE
#             WHEN SUM((b.qty / t.total_qty) * 100)
#                  OVER (ORDER BY b.qty DESC) <= 60 THEN 'A'
#             WHEN SUM((b.qty / t.total_qty) * 100)
#                  OVER (ORDER BY b.qty DESC) <= 90 THEN 'B'
#             ELSE 'C'
#         END AS qty_class
#     FROM base b
#     CROSS JOIN totals t
# )

# SELECT
#     w.item_code,
#     w.mcluster,
#     w.cfa,
#     w.qty,
#     w.wt,
#     w.wt_share_perc,
#     w.cum_wt_share_perc,
#     q.qty_share_perc,
#     q.cum_qty_share_perc,
#     w.wt_class,
#     q.qty_class,
#     w.wt_class || q.qty_class AS class_combined
# FROM wt_classified w
# LEFT JOIN qty_classified q
#   ON w.item_code = q.item_code
# ORDER BY wt_class, qty_class;

# """
PLAIN_SQL_CLASS = """
WITH base AS (
    SELECT 
        item_code,
        mcluster,
        cfa,
        sold_qty AS qty,
        sold_wt  AS wt
    FROM base_data
    WHERE LOWER(mcluster) = 'plain'
),

/* ------------------------------
   VALID ITEMS (WT > 0 AND QTY > 0)
--------------------------------*/
base_valid AS (
    SELECT *
    FROM base
    WHERE wt > 0
      AND qty > 0
),

totals AS MATERIALIZED (
    SELECT 
        SUM(wt)::numeric  AS total_wt,
        SUM(qty)::numeric AS total_qty
    FROM base_valid
),

wt_classified AS (
    SELECT
        b.item_code,
        b.mcluster,
        b.cfa,
        b.qty,
        b.wt,

        ROUND((b.wt / t.total_wt) * 100, 4) AS wt_share_perc,

        ROUND(
            SUM((b.wt / t.total_wt) * 100)
            OVER (ORDER BY b.wt DESC),
        4) AS cum_wt_share_perc,

        CASE
            WHEN SUM((b.wt / t.total_wt) * 100)
                 OVER (ORDER BY b.wt DESC) <= 60 THEN 'A'
            WHEN SUM((b.wt / t.total_wt) * 100)
                 OVER (ORDER BY b.wt DESC) <= 90 THEN 'B'
            ELSE 'C'
        END AS wt_class
    FROM base_valid b
    CROSS JOIN totals t
),

qty_classified AS (
    SELECT
        b.item_code,

        ROUND((b.qty / t.total_qty) * 100, 4) AS qty_share_perc,

        ROUND(
            SUM((b.qty / t.total_qty) * 100)
            OVER (ORDER BY b.qty DESC),
        4) AS cum_qty_share_perc,

        CASE
            WHEN SUM((b.qty / t.total_qty) * 100)
                 OVER (ORDER BY b.qty DESC) <= 60 THEN 'A'
            WHEN SUM((b.qty / t.total_qty) * 100)
                 OVER (ORDER BY b.qty DESC) <= 90 THEN 'B'
            ELSE 'C'
        END AS qty_class
    FROM base_valid b
    CROSS JOIN totals t
),

valid_final AS (
    SELECT
        w.item_code,
        w.mcluster,
        w.cfa,
        w.qty,
        w.wt,
        w.wt_share_perc,
        w.cum_wt_share_perc,
        q.qty_share_perc,
        q.cum_qty_share_perc,
        w.wt_class,
        q.qty_class,
        w.wt_class || q.qty_class AS class_combined
    FROM wt_classified w
    LEFT JOIN qty_classified q
      ON w.item_code = q.item_code
),

/* ------------------------------
   D CLASS ITEMS (WT <= 0 OR QTY <= 0)
--------------------------------*/
d_class AS (
    SELECT
        item_code,
        mcluster,
        cfa,
        qty,
        wt,
        0::numeric AS wt_share_perc,
        0::numeric AS cum_wt_share_perc,
        0::numeric AS qty_share_perc,
        0::numeric AS cum_qty_share_perc,
        'D' AS wt_class,
        'D' AS qty_class,
        'DD' AS class_combined
    FROM base
    WHERE wt <= 0
       OR qty <= 0
)

SELECT *
FROM valid_final

UNION ALL

SELECT *
FROM d_class

ORDER BY wt_class, qty_class;
"""

def run_plain_classification(con):
    return run_duckdb_query(con, PLAIN_SQL_CLASS)


# =====================================================
# STUDDED CLUSTER CLASSIFICATION (SOLD_VALUE + SOLD_QTY)
# =====================================================
# STUDDED_SQL_CLASS = """
# WITH base AS (
#     SELECT
#         item_code,
#         mcluster,
#         cfa,
#         sold_qty   AS qty,
#         sold_value AS value
#     FROM base_data
#     WHERE LOWER(mcluster) = 'studded'
# ),

# totals AS MATERIALIZED (
#     SELECT 
#         SUM(value)::numeric AS total_value,
#         SUM(qty)::numeric   AS total_qty
#     FROM base
# ),

# value_classified AS (
#     SELECT
#         b.item_code,
#         b.mcluster,
#         b.cfa,
#         b.qty,
#         b.value,

#         /* VALUE SHARE */
#         ROUND((b.value / t.total_value) * 100, 4) AS value_share_perc,

#         /* CUM VALUE SHARE */
#         ROUND(
#             SUM((b.value / t.total_value) * 100)
#             OVER (ORDER BY b.value DESC),
#         4) AS cum_value_share_perc,

#         CASE
#             WHEN SUM((b.value / t.total_value) * 100)
#                  OVER (ORDER BY b.value DESC) <= 60 THEN 'A'
#             WHEN SUM((b.value / t.total_value) * 100)
#                  OVER (ORDER BY b.value DESC) <= 90 THEN 'B'
#             ELSE 'C'
#         END AS value_class
#     FROM base b
#     CROSS JOIN totals t
# ),

# qty_classified AS (
#     SELECT
#         b.item_code,

#         /* QTY SHARE */
#         ROUND((b.qty / t.total_qty) * 100, 4) AS qty_share_perc,

#         /* CUM QTY SHARE */
#         ROUND(
#             SUM((b.qty / t.total_qty) * 100)
#             OVER (ORDER BY b.qty DESC),
#         4) AS cum_qty_share_perc,

#         CASE
#             WHEN SUM((b.qty / t.total_qty) * 100)
#                  OVER (ORDER BY b.qty DESC) <= 60 THEN 'A'
#             WHEN SUM((b.qty / t.total_qty) * 100)
#                  OVER (ORDER BY b.qty DESC) <= 90 THEN 'B'
#             ELSE 'C'
#         END AS qty_class
#     FROM base b
#     CROSS JOIN totals t
# )

# SELECT
#     v.item_code,
#     v.mcluster,
#     v.cfa,
#     v.qty,
#     v.value,
#     v.value_share_perc,
#     v.cum_value_share_perc,
#     q.qty_share_perc,
#     q.cum_qty_share_perc,
#     v.value_class,
#     q.qty_class,
#     v.value_class || q.qty_class AS class_combined
# FROM value_classified v
# LEFT JOIN qty_classified q
#   ON v.item_code = q.item_code
# ORDER BY value_class, qty_class;

# """

STUDDED_SQL_CLASS = """
WITH base AS (
    SELECT
        item_code,
        mcluster,
        cfa,
        sold_qty   AS qty,
        sold_value AS value
    FROM base_data
    WHERE LOWER(mcluster) = 'studded'
),

/* ------------------------------
   VALID ITEMS (VALUE > 0 AND QTY > 0)
--------------------------------*/
base_valid AS (
    SELECT *
    FROM base
    WHERE value > 0
      AND qty > 0
),

totals AS MATERIALIZED (
    SELECT 
        SUM(value)::numeric AS total_value,
        SUM(qty)::numeric   AS total_qty
    FROM base_valid
),

value_classified AS (
    SELECT
        b.item_code,
        b.mcluster,
        b.cfa,
        b.qty,
        b.value,

        ROUND((b.value / t.total_value) * 100, 4) AS value_share_perc,

        ROUND(
            SUM((b.value / t.total_value) * 100)
            OVER (ORDER BY b.value DESC),
        4) AS cum_value_share_perc,

        CASE
            WHEN SUM((b.value / t.total_value) * 100)
                 OVER (ORDER BY b.value DESC) <= 60 THEN 'A'
            WHEN SUM((b.value / t.total_value) * 100)
                 OVER (ORDER BY b.value DESC) <= 90 THEN 'B'
            ELSE 'C'
        END AS value_class
    FROM base_valid b
    CROSS JOIN totals t
),

qty_classified AS (
    SELECT
        b.item_code,

        ROUND((b.qty / t.total_qty) * 100, 4) AS qty_share_perc,

        ROUND(
            SUM((b.qty / t.total_qty) * 100)
            OVER (ORDER BY b.qty DESC),
        4) AS cum_qty_share_perc,

        CASE
            WHEN SUM((b.qty / t.total_qty) * 100)
                 OVER (ORDER BY b.qty DESC) <= 60 THEN 'A'
            WHEN SUM((b.qty / t.total_qty) * 100)
                 OVER (ORDER BY b.qty DESC) <= 90 THEN 'B'
            ELSE 'C'
        END AS qty_class
    FROM base_valid b
    CROSS JOIN totals t
),

valid_final AS (
    SELECT
        v.item_code,
        v.mcluster,
        v.cfa,
        v.qty,
        v.value,
        v.value_share_perc,
        v.cum_value_share_perc,
        q.qty_share_perc,
        q.cum_qty_share_perc,
        v.value_class,
        q.qty_class,
        v.value_class || q.qty_class AS class_combined
    FROM value_classified v
    LEFT JOIN qty_classified q
      ON v.item_code = q.item_code
),

/* ------------------------------
   D CLASS ITEMS (VALUE <= 0 OR QTY <= 0)
--------------------------------*/
d_class AS (
    SELECT
        item_code,
        mcluster,
        cfa,
        qty,
        value,
        0::numeric AS value_share_perc,
        0::numeric AS cum_value_share_perc,
        0::numeric AS qty_share_perc,
        0::numeric AS cum_qty_share_perc,
        'D' AS value_class,
        'D' AS qty_class,
        'DD' AS class_combined
    FROM base
    WHERE value <= 0
       OR qty <= 0
)

SELECT *
FROM valid_final

UNION ALL

SELECT *
FROM d_class

ORDER BY value_class, qty_class;
"""

def run_studded_classification(con):
    return run_duckdb_query(con, STUDDED_SQL_CLASS)


# =====================================================
# ROUTER
# =====================================================
def run_classification(con, cluster: str):
    cluster = cluster.lower()

    if cluster == "plain":
        return run_plain_classification(con)

    elif cluster == "studded":
        return run_studded_classification(con)

    else:
        raise ValueError(f"Unsupported cluster: {cluster}")
