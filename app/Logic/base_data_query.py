# app/logic/base_data_query.py
import pandas as pd


# def get_base_sales_query(
#     start_date: str,
#     end_date: str,
#     store_levels: list[str],
#     clusters: list[str]
# ) -> str:
 
#     # level_str = ",".join([f"'{lvl}'" for lvl in store_levels])
#     # cluster_str = ",".join([f"'{c}'" for c in clusters])
#     # Ensure empty string is always included
#     levels_with_empty = set(store_levels)
#     levels_with_empty.add("")   # adds ''

#     level_str = ",".join([f"'{lvl}'" for lvl in levels_with_empty])
#     cluster_str = ",".join([f"'{c}'" for c in clusters])

#     return f"""
#     WITH filtered AS (
#         SELECT 
#             p.item_code,
#             p.catpb,
#             p.cfa,
#             p.prod_group,
#             p.mcluster,
#             COALESCE(SUM(f.qty), 0) AS qty,
#             COALESCE(SUM(f.wt), 0) AS wt,
#             COALESCE(SUM(f.value), 0) AS value,
#             f.loccode,
#             f.region
#         FROM  jewsmr.pricemaster p
#         LEFT JOIN  jewsmr.payout f
#             ON p.item_code = f.item_code
#             AND f.docdate BETWEEN '{start_date}' AND '{end_date}'
#             AND f.brand = 'TANISHQ'
#             AND f.level IN ({level_str})
#         WHERE trim(p.ps)='R' 
#         AND trim(p.ifi)='Y'
#         AND LENGTH(p.item_code) = 14
#         AND p.mcluster IN ({cluster_str})
#         AND SUBSTRING(p.item_code, 1, 1) IN ('5','7','H','S','T')
#         AND SUBSTRING(f.lotno,1,2) <> '2T'
#         AND p.cfa NOT IN ('90','91','A3','B1','B2','B3','B4','C7')
#         AND p.brand = 'TANISHQ'
#     ),

#     agg AS (
#         SELECT 
#             item_code,
#             catpb,
#             prod_group,
#             mcluster,
#             cfa,
#             COUNT(DISTINCT loccode) AS count_loccode,
#             COUNT(DISTINCT region) AS count_region,
#             SUM(qty)   AS qty,
#             SUM(wt)    AS wt,
#             SUM(value) AS value
#         FROM filtered
#         GROUP BY item_code, catpb, prod_group, mcluster, cfa
#     ),

#     ranked AS (
#         SELECT *,
#             ROW_NUMBER() OVER (PARTITION BY item_code ORDER BY cfa) AS rn
#         FROM agg
#     )

#     SELECT 
#         item_code,
#         catpb,
#         prod_group,
#         cfa,
#         qty   AS sold_qty,
#         wt    AS sold_wt,
#         value AS sold_value,
#         mcluster,
#         count_loccode,
#         count_region
#     FROM ranked
#     WHERE rn = 1;
#     """
# ===================== ATTRIBUTE FETCH =====================


def get_base_sales_query(
    start_date: str,
    end_date: str,
    store_levels: list[str],
    clusters: list[str]
) -> str:

    levels_with_empty = set(store_levels)
    levels_with_empty.add("")

    level_str = ",".join([f"'{lvl}'" for lvl in levels_with_empty])
    cluster_str = ",".join([f"'{c.strip().upper()}'" for c in clusters])

    return f"""
    WITH base_items AS (
        SELECT
            p.item_code,
            p.catpb,
            p.prod_group,
            p.mcluster,
            p.cfa,
            CASE
                WHEN p.needstate IS NULL
                  OR TRIM(p.needstate) = ''
                  OR UPPER(TRIM(p.needstate)) IN ('PLAINNIL', 'STUDDEDNIL')
                THEN '#NULL_NEEDSTATE'
                ELSE UPPER(TRIM(p.needstate))
            END AS needstate
        FROM sem_pu_jewel.v_tgt_jewsmr_pricemaster p
        WHERE TRIM(p.ps) = 'R'
          AND TRIM(p.ifi) = 'Y'
          AND LENGTH(p.item_code) = 14
          AND UPPER(p.mcluster) IN ({cluster_str})
          AND SUBSTRING(p.item_code, 1, 1) IN ('5','7','H','S','T')
          AND p.cfa NOT IN ('90','91','A3','B1','B2','B3','B4','C7')
          AND p.brand = 'TANISHQ'
    ),

    sales AS (
        SELECT
            f.item_code,
            SUM(f.qty)   AS sold_qty,
            SUM(f.wt)    AS sold_wt,
            SUM(f.value) AS sold_value,
            COUNT(DISTINCT f.loccode) AS count_loccode,
            COUNT(DISTINCT f.region)  AS count_region
        FROM sem_pu_jewel.v_tgt_jewsmr_payout f
        WHERE f.docdate BETWEEN '{start_date}' AND '{end_date}'
          AND f.brand = 'TANISHQ'
          AND f.level IN ({level_str})
          AND SUBSTRING(f.lotno,1,2) <> '2T'
        GROUP BY f.item_code
    )

    SELECT
        b.item_code,
        b.catpb,
        b.prod_group,
        b.cfa,
        b.needstate,
        COALESCE(s.sold_qty, 0)   AS sold_qty,
        COALESCE(s.sold_wt, 0)    AS sold_wt,
        COALESCE(s.sold_value, 0) AS sold_value,
        b.mcluster,
        COALESCE(s.count_loccode, 0) AS count_loccode,
        COALESCE(s.count_region, 0)  AS count_region
    FROM base_items b
    LEFT JOIN sales s
        ON b.item_code = s.item_code;
    """


def get_fg_front_query(
    start_date: str, 
    end_date: str,
    clusters: list[str]
) -> str:
    cluster_str = ",".join([f"'{c}'" for c in clusters])

    return f"""
    WITH base_items AS (
        SELECT
            p.item_code,
            p.mcluster
        FROM sem_pu_jewel.v_tgt_jewsmr_pricemaster p
        WHERE TRIM(p.ps) = 'R'
          AND TRIM(p.ifi) = 'Y'
          AND LENGTH(p.item_code) = 14
          AND p.mcluster IN ({cluster_str})
          AND SUBSTRING(p.item_code, 1, 1) IN ('5','7','H','S','T')
          AND p.cfa NOT IN ('90','91','A3','B1','B2','B3','B4','C7')
          AND p.brand = 'TANISHQ'
    ),

    fg_filtered AS (
        SELECT
            fg.item_code,
            fg.std_wt,
            fg.ucpvalue,
            fg.qty
        FROM sem_pu_jewel.v_tgt_jewsmr_fg fg
        JOIN base_items b
          ON fg.item_code = b.item_code
        WHERE fg.stype NOT IN ('WIP', 'OFFLINE')
          AND SUBSTRING(fg.lotno,1,2) <> '2T'
          AND fg.org = 'BTQ'
          AND fg.whse <> 'GIT'
          AND fg.brand = 'TANISHQ'
          AND fg.level IN ('L1','L2')
    ),

    fg_agg AS (
        SELECT
            item_code,
            SUM(std_wt)   AS total_stock_wt,
            SUM(ucpvalue) AS total_current_stock_value,
            SUM(qty)      AS stock_qty
        FROM fg_filtered
        GROUP BY item_code
    )

    SELECT
        b.item_code,
        b.mcluster,
        COALESCE(f.total_stock_wt, 0)   AS total_stock_wt,
        COALESCE(f.total_current_stock_value, 0) AS total_current_stock_value,
        COALESCE(f.stock_qty, 0)        AS stock_qty
    FROM base_items b
    LEFT JOIN fg_agg f
      ON b.item_code = f.item_code;
    """



def get_fg_front_backend_query(
    start_date: str,
    end_date: str,
    clusters: list[str]
) -> str:

    cluster_str = ",".join([f"'{c}'" for c in clusters])

    return f"""
    WITH base_items AS (
        SELECT
            p.item_code,
            p.mcluster
        FROM sem_pu_jewel.v_tgt_jewsmr_pricemaster p
        WHERE TRIM(p.ps) = 'R'
          AND TRIM(p.ifi) = 'Y'
          AND LENGTH(p.item_code) = 14
          AND p.mcluster IN ({cluster_str})
          AND SUBSTRING(p.item_code, 1, 1) IN ('5','7','H','S','T')
          AND p.cfa NOT IN ('90','91','A3','B1','B2','B3','B4','C7')
          AND p.brand = 'TANISHQ'
    ),

    fg_filtered AS (
        SELECT
            fg.item_code,
            fg.std_wt,
            fg.ucpvalue,
            fg.qty
        FROM sem_pu_jewel.v_tgt_jewsmr_fg fg
        JOIN base_items b
          ON fg.item_code = b.item_code
        WHERE fg.stype NOT IN ('WIP', 'OFFLINE')
          AND SUBSTRING(fg.lotno,1,2) <> '2T'
          AND fg.level IN ('L1','L2')
    ),

    fg_agg AS (
        SELECT
            item_code,
            SUM(std_wt)   AS total_stock_wt,
            SUM(ucpvalue) AS total_current_stock_value,
            SUM(qty)      AS stock_qty
        FROM fg_filtered
        GROUP BY item_code
    )

    SELECT
        b.item_code,
        b.mcluster,
        COALESCE(f.total_stock_wt, 0)   AS total_stock_wt,
        COALESCE(f.total_current_stock_value, 0) AS total_current_stock_value,
        COALESCE(f.stock_qty, 0)        AS stock_qty
    FROM base_items b
    LEFT JOIN fg_agg f
      ON b.item_code = f.item_code;
    """


def get_avg_inventory_query(
    start_date: str,
    end_date: str,
    clusters: list[str],
    frontend_only: bool
) -> tuple[str, int]:

    start = pd.to_datetime(start_date)
    end = pd.to_datetime(end_date)

    # ---- Day count for stock turn ----
    day_count = (end - start).days + 1

    # ---- Month list ----
    months = pd.date_range(start=start, end=end, freq="MS")
    ym_list = [d.strftime("%Y%m") for d in months]
    ym_str = ",".join([f"'{ym}'" for ym in ym_list])
    month_count = len(ym_list)

    cluster_str = ",".join([f"'{c}'" for c in clusters])
    org_filter = "m.org = 'BTQ'" if frontend_only else "m.org <> 'OFFLINE'"

    avg_inventory_sql = f"""
    WITH base_items AS (
        SELECT
            p.item_code,
            p.mcluster
        FROM sem_pu_jewel.v_tgt_jewsmr_pricemaster p
        WHERE TRIM(p.ps) = 'R'
          AND TRIM(p.ifi) = 'Y'
          AND LENGTH(p.item_code) = 14
          AND p.mcluster IN ({cluster_str})
          AND SUBSTRING(p.item_code, 1, 1) IN ('5','7','H','S','T')
          AND p.cfa NOT IN ('90','91','A3','B1','B2','B3','B4','C7')
          AND p.brand = 'TANISHQ'
    ),

    inv_filtered AS (
        SELECT
            m.item_code,
            m.qty,
            m.std_wt,
            m.value
        FROM sem_pu_jewel.v_tgt_jewsmr_monthend_inv m
        JOIN base_items b
          ON m.item_code = b.item_code
        WHERE m.stype NOT IN ('WIP','OFFLINE')
          AND SUBSTRING(m.lotno,1,2) <> '2T'
          AND {org_filter}
          AND m.whse <> 'GIT'
          AND m.brand = 'TANISHQ'
          AND m.level IN ('L1','L2')
          AND m.mcluster IN ({cluster_str})
          AND m.yearmonth IN ({ym_str})
    ),

    inv_agg AS (
        SELECT
            item_code,
            SUM(qty)     AS sum_qty,
            SUM(std_wt)  AS sum_wt,
            SUM(value)   AS sum_value
        FROM inv_filtered
        GROUP BY item_code
    )

    SELECT
        b.item_code,
        b.mcluster,
        COALESCE(i.sum_qty, 0)    / {month_count} AS avg_inv_qty,
        COALESCE(i.sum_wt, 0)     / {month_count} AS avg_inv_wt,
        COALESCE(i.sum_value, 0)  / {month_count} AS avg_inv_value
    FROM base_items b
    LEFT JOIN inv_agg i
      ON b.item_code = i.item_code;
    """

    return avg_inventory_sql, day_count

# ====================fetching distinct logic1===================
def get_distinct_needstate_query(
    start_date: str,
    end_date: str,
    store_levels: list[str],
    clusters: list[str]
) -> str:

    levels_with_empty = set(store_levels)
    levels_with_empty.add("")

    level_str = ",".join([f"'{lvl}'" for lvl in levels_with_empty])
    cluster_str = ",".join([f"'{c}'" for c in clusters])

    return f"""
            SELECT DISTINCT
            CASE
                WHEN p.needstate IS NULL
                  OR TRIM(p.needstate) = ''
                  OR UPPER(TRIM(p.needstate)) IN ('PLAINNIL', 'STUDDEDNIL')
                THEN '#NULL_NEEDSTATE'
                ELSE UPPER(TRIM(p.needstate))
            END AS needstate
        FROM sem_pu_jewel.v_tgt_jewsmr_pricemaster p
        LEFT JOIN sem_pu_jewel.v_tgt_jewsmr_payout f
            ON p.item_code = f.item_code
        WHERE TRIM(p.ps) = 'R'
        AND TRIM(p.ifi) = 'Y'
        AND LENGTH(p.item_code) = 14
        AND UPPER(f.mcluster) IN ({cluster_str})
        AND SUBSTRING(p.item_code, 1, 1) IN ('5','7','H','S','T')
        AND p.cfa NOT IN ('90','91','A3','B1','B2','B3','B4','C7')
        AND f.docdate BETWEEN '{start_date}' AND '{end_date}'
        AND f.brand = 'TANISHQ'
        AND f.level IN ({level_str})
        AND SUBSTRING(f.lotno,1,2) <> '2T'
        ORDER BY needstate;
    """

# ------------------------------active catpb list base query----------------

# def get_dynamic_query_catpb_overall(
#     start_date: str,
#     end_date: str,
#     store_levels: list[str],
#     mclusters: list[str]
# ) -> str:
#     """
#     Base sales query for Logic-2.
#     mcluster is FIRST-LEVEL mandatory filter.
#     """

#     # ------------------------------
#     # Validate mcluster
#     # ------------------------------
#     if not mclusters:
#         raise ValueError("mclusters is mandatory and cannot be empty")

#     VALID_CLUSTERS = {"PLAIN", "STUDDED"}
#     cluster_set = {c.strip().upper() for c in mclusters}

#     invalid = cluster_set - VALID_CLUSTERS
#     if invalid:
#         raise ValueError(f"Invalid mcluster(s): {invalid}")

#     cluster_str = ",".join([f"'{c}'" for c in cluster_set])

#     # ------------------------------
#     # Store level filter
#     # ------------------------------
#     if isinstance(store_levels, list):
#         levels_with_empty = set(store_levels)
#         levels_with_empty.add("")
#     else:
#         levels_with_empty = {store_levels, ""}

#     level_str = ",".join([f"'{lvl}'" for lvl in levels_with_empty])

#     # ------------------------------
#     # Final SQL
#     # ------------------------------
#     query = f"""
#     WITH filtered AS (
#         SELECT 
#             p.item_code,
#             p.catpb,
#             p.cfa,
#             CASE
#                 WHEN p.needstate IS NULL
#                   OR TRIM(p.needstate) = ''
#                   OR UPPER(TRIM(p.needstate)) IN ('PLAINNIL', 'STUDDEDNIL')
#                 THEN '#NULL_NEEDSTATE'
#                 ELSE UPPER(TRIM(p.needstate))
#             END AS needstate,
#             p.prod_group,
#             f.mcluster,
#             f.qty,
#             f.wt,
#             f.value,
#             f.loccode,
#             f.region
#         FROM jewsmr.pricemaster p
#         LEFT JOIN jewsmr.payout f 
#             ON p.item_code = f.item_code
#         WHERE 
#             LENGTH(p.item_code) = 14
#             AND SUBSTRING(p.item_code, 1, 1) IN ('5','7','H','S','T')
#             AND SUBSTRING(f.lotno, 1, 2) <> '2T'
#             AND p.cfa NOT IN ('90','91','A3','B1','B2','B3','B4','C7')
#             AND f.docdate BETWEEN '{start_date}' AND '{end_date}'
#             AND f.brand = 'TANISHQ'
#             AND f.level IN ({level_str})
#             AND UPPER(f.mcluster) IN ({cluster_str})
#     ),

#     agg AS (
#         SELECT 
#             item_code,
#             catpb,
#             prod_group,
#             mcluster,
#             cfa,
#             needstate,
#             COUNT(DISTINCT loccode) AS count_loccode,
#             COUNT(DISTINCT region) AS count_region,
#             SUM(qty)   AS qty,
#             SUM(wt)    AS wt,
#             SUM(value) AS value
#         FROM filtered
#         GROUP BY item_code, catpb, prod_group, mcluster, cfa, needstate
#     ),

#     ranked AS (
#         SELECT *,
#             ROW_NUMBER() OVER (PARTITION BY item_code ORDER BY cfa) AS rn
#         FROM agg
#     )

#     SELECT
#         item_code,
#         catpb,
#         prod_group,
#         cfa,
#         needstate,
#         qty   AS sold_qty,
#         wt    AS sold_wt,
#         value AS sold_value,
#         mcluster,
#         count_loccode,
#         count_region
#     FROM ranked
#     WHERE rn = 1;
#     """

#     return query

def get_dynamic_query_catpb_overall(
    start_date: str,
    end_date: str,
    store_levels: list[str],
    mclusters: list[str]
) -> str:
    """
    Base sales query for Logic-2.
    mcluster is FIRST-LEVEL mandatory filter.
    """

    # ------------------------------
    # Validate mcluster
    # ------------------------------
    if not mclusters:
        raise ValueError("mclusters is mandatory and cannot be empty")

    VALID_CLUSTERS = {"PLAIN", "STUDDED"}
    cluster_set = {c.strip().upper() for c in mclusters}

    invalid = cluster_set - VALID_CLUSTERS
    if invalid:
        raise ValueError(f"Invalid mcluster(s): {invalid}")

    cluster_str = ",".join([f"'{c}'" for c in cluster_set])

    # ------------------------------
    # Store level filter
    # ------------------------------
    if isinstance(store_levels, list):
        levels_with_empty = set(store_levels)
        levels_with_empty.add("")
    else:
        levels_with_empty = {store_levels, ""}

    level_str = ",".join([f"'{lvl}'" for lvl in levels_with_empty])

    # ------------------------------
    # Apply CATPB filter ONLY for PLAIN
    # ------------------------------
    # is_plain_only = (cluster_set == {"PLAIN"})
    # catpb_plain_condition = ""
    # if is_plain_only:
    #     catpb_plain_condition = "AND UPPER(p.catpb) LIKE '%PLAIN%'"

    # ------------------------------
    # Final SQL
    # ------------------------------
    query = f"""
    WITH filtered AS (
        SELECT 
            p.item_code,
            p.catpb,
            p.cfa,
            CASE
                WHEN p.needstate IS NULL
                  OR TRIM(p.needstate) = ''
                  OR UPPER(TRIM(p.needstate)) IN ('PLAINNIL', 'STUDDEDNIL')
                THEN '#NULL_NEEDSTATE'
                ELSE UPPER(TRIM(p.needstate))
            END AS needstate,
            p.prod_group,
            f.mcluster,
            f.qty,
            f.wt,
            f.value,
            f.loccode,
            f.region
        FROM sem_pu_jewel.v_tgt_jewsmr_pricemaster p
        LEFT JOIN sem_pu_jewel.v_tgt_jewsmr_payout f 
            ON p.item_code = f.item_code
        WHERE 
            LENGTH(p.item_code) = 14
            AND SUBSTRING(p.item_code, 1, 1) IN ('5','7','H','S','T')
            AND SUBSTRING(f.lotno, 1, 2) <> '2T'
            AND p.cfa NOT IN ('90','91','A3','B1','B2','B3','B4','C7')
            AND f.docdate BETWEEN '{start_date}' AND '{end_date}'
            AND f.brand = 'TANISHQ'
            AND f.level IN ({level_str})
            AND UPPER(f.mcluster) IN ({cluster_str})    
    ),

    agg AS (
        SELECT 
            item_code,
            catpb,
            prod_group,
            mcluster,
            cfa,
            needstate,
            COUNT(DISTINCT loccode) AS count_loccode,
            COUNT(DISTINCT region) AS count_region,
            SUM(qty)   AS qty,
            SUM(wt)    AS wt,
            SUM(value) AS value
        FROM filtered
        GROUP BY item_code, catpb, prod_group, mcluster, cfa, needstate
    ),

    ranked AS (
        SELECT *,
            ROW_NUMBER() OVER (PARTITION BY item_code ORDER BY cfa) AS rn
        FROM agg
    )

    SELECT
        item_code,
        catpb,
        prod_group,
        cfa,
        needstate,
        qty   AS sold_qty,
        wt    AS sold_wt,
        value AS sold_value,
        mcluster,
        count_loccode,
        count_region
    FROM ranked
    WHERE rn = 1;
    """

    return query


def get_fg_front_query_logic2(
    start_date: str,
    end_date: str,
    clusters: list[str]
) -> str:
    cluster_str = ",".join([f"'{c}'" for c in clusters])

    return f"""
    WITH base_items AS (
        SELECT DISTINCT f.item_code
        FROM sem_pu_jewel.v_tgt_jewsmr_payout f
        WHERE f.docdate BETWEEN '{start_date}' AND '{end_date}'
          AND f.brand = 'TANISHQ'
          AND f.mcluster IN ({cluster_str})
          AND LENGTH(f.item_code) = 14
          AND SUBSTRING(f.lotno,1,2) <> '2T'
    )
    SELECT 
        fg.item_code,
        fg.mcluster,
        SUM(fg.std_wt)   AS total_stock_wt,
        SUM(fg.ucpvalue) AS total_current_stock_value,
        SUM(fg.qty)      AS stock_qty
    FROM sem_pu_jewel.v_tgt_jewsmr_fg fg
    JOIN base_items b
      ON fg.item_code = b.item_code
    WHERE fg.stype NOT IN ('WIP', 'OFFLINE')
      AND SUBSTRING(fg.lotno,1,2) <> '2T'
      AND fg.org = 'BTQ'
      AND fg.whse <> 'GIT'
      AND fg.brand = 'TANISHQ'
      AND fg.level IN ('L1','L2')
    GROUP BY fg.item_code, fg.mcluster;
    """


def get_fg_front_backend_query_logic2(
    start_date: str,
    end_date: str,
    clusters: list[str]
) -> str:
    cluster_str = ",".join([f"'{c}'" for c in clusters])

    return f"""
    WITH base_items AS (
        SELECT DISTINCT item_code
        FROM sem_pu_jewel.v_tgt_jewsmr_payout
        WHERE docdate BETWEEN '{start_date}' AND '{end_date}'
          AND brand = 'TANISHQ'
          AND mcluster IN ({cluster_str})
          AND LENGTH(item_code) = 14
          AND SUBSTRING(lotno,1,2) <> '2T'
    )
    SELECT 
        fg.item_code,
        fg.mcluster,
        SUM(fg.std_wt)   AS total_stock_wt,
        SUM(fg.ucpvalue) AS total_current_stock_value,
        SUM(fg.qty)      AS stock_qty
    FROM sem_pu_jewel.v_tgt_jewsmr_fg fg
    JOIN base_items b
      ON fg.item_code = b.item_code
    WHERE fg.stype NOT IN ('WIP', 'OFFLINE')
      AND SUBSTRING(fg.lotno,1,2) <> '2T'
      AND fg.level IN ('L1','L2')
    GROUP BY fg.item_code, fg.mcluster
    """

def get_avg_inventory_query_logic2(
    start_date: str,
    end_date: str,
    clusters: list[str],
    frontend_only: bool
) -> str:
    start = pd.to_datetime(start_date)
    end = pd.to_datetime(end_date)
    day_count = (end - start).days + 1
    months = pd.date_range(start=start, end=end, freq="MS")
    ym_list = [d.strftime("%Y%m") for d in months]
    ym_str = ",".join([f"'{ym}'" for ym in ym_list])
    month_count = len(ym_list)
    cluster_str = ",".join([f"'{c}'" for c in clusters])
    org_filter = "m.org = 'BTQ'" if frontend_only else "m.org <> 'OFFLINE'"

    avg_inventory_sql = f"""
    WITH base_items AS (
        SELECT DISTINCT item_code
        FROM sem_pu_jewel.v_tgt_jewsmr_payout
        WHERE docdate BETWEEN '{start_date}' AND '{end_date}'
          AND brand = 'TANISHQ'
          AND mcluster IN ({cluster_str})
          AND LENGTH(item_code) = 14
          AND SUBSTRING(lotno,1,2) <> '2T'
    )
    SELECT 
        m.item_code,
        m.mcluster,
        SUM(m.qty)     / {month_count} AS avg_inv_qty,
        SUM(m.std_wt)  / {month_count} AS avg_inv_wt,
        SUM(m.value)   / {month_count} AS avg_inv_value
    FROM sem_pu_jewel.v_tgt_jewsmr_monthend_inv m
    JOIN base_items b
      ON m.item_code = b.item_code
    WHERE m.stype NOT IN ('WIP','OFFLINE')
      AND SUBSTRING(m.lotno,1,2) <> '2T'
      AND {org_filter}
      AND m.whse <> 'GIT'
      AND m.brand = 'TANISHQ'
      AND m.level IN ('L1','L2')
      AND m.mcluster IN ({cluster_str})
      AND m.yearmonth IN ({ym_str})
    GROUP BY m.item_code, m.mcluster
    """
    return avg_inventory_sql,day_count


def get_distinct_needstate_query_catpb_overall(
    start_date: str,
    end_date: str,
    store_levels: list[str],
    mclusters: list[str]
) -> str:

    if not mclusters:
        raise ValueError("mclusters is mandatory and cannot be empty")

    VALID_CLUSTERS = {"PLAIN", "STUDDED"}
    cluster_set = {c.strip().upper() for c in mclusters}

    invalid = cluster_set - VALID_CLUSTERS
    if invalid:
        raise ValueError(f"Invalid mcluster(s): {invalid}")

    cluster_str = ",".join(f"'{c}'" for c in cluster_set)

    if isinstance(store_levels, list):
        levels_with_empty = set(store_levels)
        levels_with_empty.add("")
    else:
        levels_with_empty = {store_levels, ""}

    level_str = ",".join(f"'{lvl}'" for lvl in levels_with_empty)

    return f"""
    SELECT DISTINCT
        CASE
            WHEN p.needstate IS NULL
              OR TRIM(p.needstate) = ''
              OR UPPER(TRIM(p.needstate)) IN ('PLAINNIL', 'STUDDEDNIL')
            THEN '#NULL_NEEDSTATE'
            ELSE UPPER(TRIM(p.needstate))
        END AS needstate
    FROM sem_pu_jewel.v_tgt_jewsmr_pricemaster p
    LEFT JOIN sem_pu_jewel.v_tgt_jewsmr_payout f
        ON p.item_code = f.item_code
    WHERE
        LENGTH(p.item_code) = 14
        AND SUBSTRING(p.item_code, 1, 1) IN ('5','7','H','S','T')
        AND SUBSTRING(f.lotno, 1, 2) <> '2T'
        AND p.cfa NOT IN ('90','91','A3','B1','B2','B3','B4','C7')
        AND f.docdate BETWEEN '{start_date}' AND '{end_date}'
        AND f.brand = 'TANISHQ'
        AND f.level IN ({level_str})
        AND UPPER(f.mcluster) IN ({cluster_str})
    ORDER BY needstate;
    """
