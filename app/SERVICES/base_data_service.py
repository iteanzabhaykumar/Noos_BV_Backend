from app.Logic.base_data_query import (
    get_base_sales_query,
    get_fg_front_query,
    get_fg_front_backend_query,
    get_avg_inventory_query,
    get_distinct_needstate_query
)
from app.db.data_utils import (
    run_polars_dataframe,
    create_duckdb_session_polars,
    run_duckdb_query
)
from app.CORE.logger import get_logger
from app.Logic.classification_logics import run_classification
from app.Logic.itemLevel_calc import run_sellthrough, run_stockturn
from app.SERVICES.needstate_filter import get_needstate_filter

import polars as pl

logger = get_logger("BASE_DATA_SERVICE")


# =====================================================
# BASE DATA FETCH
# =====================================================
from typing import Optional
import polars as pl


def run_attribute_fetch() -> pl.DataFrame:
    """
    Fetch latest attribute mapping (item_code, attribute)
    from Redshift for RISHI / MTR.
    """

    query = """
        SELECT
            input,
            attribute1
        FROM sem_pu_jewel.v_tgt_jewsmr_attribute
        WHERE owner = 'RISHI'
          AND project = 'MTR'
          AND date = (
              SELECT MAX(date)
              FROM sem_pu_jewel.v_tgt_jewsmr_attribute
              WHERE owner = 'RISHI'
                AND project = 'MTR'
          )
    """

    logger.info("Fetching attribute data from Redshift")
    return run_polars_dataframe(query)


def fetch_base_data_service(
    start_date: str,
    end_date: str,
    store_levels: list[str],
    cluster: str,
    stock_type: str,
    needstateList: list[str],  
):
    clusters = [cluster]

    base_sql = get_base_sales_query(
        start_date, end_date, store_levels, clusters
    )

    logger.info("Executing base sales query")
    base_df = run_polars_dataframe(base_sql)

    if base_df.is_empty():
        logger.warning("Base sales returned 0 rows")
        return base_df, None, None

    # -------------------------------------------------
    # OPTIONAL NEEDSTATE FILTER
    # -------------------------------------------------
    ns_values = get_needstate_filter(needstateList)
    if ns_values is not None:
        base_df = base_df.filter(
            pl.col("needstate").str.to_uppercase().is_in(ns_values)
        )
        if base_df.is_empty():
            logger.warning(
                f"No data after applying needstate filter: {ns_values}"
            )
            return base_df, None, None

    # -------------------------------------------------
    # DuckDB session
    # -------------------------------------------------
    con = create_duckdb_session_polars(base_df)
    con.register("base_data", base_df.to_arrow())

    # ---------- NORMALIZE STOCK TYPE ----------
    stock_type = stock_type.lower().strip()

    # ---------- FG + AVG INVENTORY ----------
    if stock_type == "frontstock":
        fg_sql = get_fg_front_query(start_date, end_date, clusters)
        avg_inventory_sql, day_count = get_avg_inventory_query(
            start_date, end_date, clusters, frontend_only=True
        )

    elif stock_type == "front+backend":
        fg_sql = get_fg_front_backend_query(start_date, end_date, clusters)
        avg_inventory_sql, day_count = get_avg_inventory_query(
            start_date, end_date, clusters, frontend_only=False
        )

    else:
        raise ValueError(f"Invalid stockType: {stock_type}")

    fg_df = run_polars_dataframe(fg_sql)
    con.register("fg_stock", fg_df.to_arrow())

    avg_df = run_polars_dataframe(avg_inventory_sql)
    con.register("avg_inventory", avg_df.to_arrow())

    return base_df, con, day_count

def fetch_base_with_classification(
    start_date: str,
    end_date: str,
    store_levels: list[str],
    cluster: str,
    stock_type: str,
    needstate: list[str]
):
    base_df, con, day_count = fetch_base_data_service(
        start_date, end_date, store_levels, cluster, stock_type, needstate
    )

    # =====================================================
    # NO DATA CASE — ALWAYS RETURN (DataFrame, summary)
    # =====================================================
    if con is None:
        empty_df = pl.DataFrame()
        return empty_df, {
            "Noos": 0,
            "BS": 0
        }

    # ---------- CLASSIFICATION ----------
    class_df = run_classification(con, cluster)
    con.register("class_df", class_df.to_arrow())

    # ---------- SELL THROUGH ----------
    sell_df = run_sellthrough(con)
    con.register("sellthrough_df", sell_df.to_arrow())

    # ---------- STOCK TURN ----------
    stockturn_df = run_stockturn(con, day_count)
    con.register("stockturn_df", stockturn_df.to_arrow())

    cluster = cluster.lower()

    # ---------- ATTRIBUTE DATA ----------
    attr_df = run_attribute_fetch()
    con.register("attr_df", attr_df.to_arrow())

    # =====================================================
    # FINAL SQL – PLAIN
    # =====================================================
    if cluster == "plain":
        final_sql = """
        SELECT
            b.*,

            c.wt,
            c.wt_share_perc,
            c.cum_wt_share_perc,
            c.qty_share_perc,
            c.cum_qty_share_perc,
            c.wt_class,
            c.qty_class,
            c.class_combined,

            s.stock_qty,
            s.total_stock_wt,
            s.total_current_stock_value,
            s.sellthrough_qty,
            s.sellthrough_wt,
            s.sellthrough_value,

            st.avg_inv_qty,
            st.avg_inv_wt,
            st.avg_inv_value,
            st.stock_turn_qty,
            st.stock_turn_wt,
            st.stock_turn_value,

            CASE
                WHEN c.class_combined = 'AA'
                 AND st.stock_turn_qty >= 3
                 AND st.stock_turn_wt  >= 3
                 AND s.sellthrough_qty >= 0.75
                 AND s.sellthrough_wt  >= 0.75
                 AND b.count_region    >= 10
                 AND b.count_loccode   >= 100
                THEN 'NOOS'

                WHEN c.class_combined IN ('AA','AB','BA','CA','AC')
                 AND st.stock_turn_qty >= 2.5
                 AND st.stock_turn_wt  >= 2.5
                 AND s.sellthrough_qty >= 0.50
                 AND s.sellthrough_wt  >= 0.50
                 AND b.count_region    >= 9
                 AND b.count_loccode   >= 100
                THEN 'BS'

                ELSE 'NONE'
            END AS noos_bs_tag

        FROM base_data b
        LEFT JOIN class_df c ON b.item_code = c.item_code
        LEFT JOIN sellthrough_df s
          ON b.item_code = s.item_code AND LOWER(b.mcluster) = s.mcluster
        LEFT JOIN stockturn_df st
          ON b.item_code = st.item_code AND LOWER(b.mcluster) = st.mcluster
        """
    else:
        # =====================================================
        # FINAL SQL – STUDDED
        # =====================================================
        final_sql = """
        SELECT
            b.*,

            c.value,
            c.value_share_perc,
            c.cum_value_share_perc,
            c.qty_share_perc,
            c.cum_qty_share_perc,
            c.value_class,
            c.qty_class,
            c.class_combined,

            s.stock_qty,
            s.total_stock_wt,
            s.total_current_stock_value,
            s.sellthrough_qty,
            s.sellthrough_wt,
            s.sellthrough_value,

            st.avg_inv_qty,
            st.avg_inv_wt,
            st.avg_inv_value,
            st.stock_turn_qty,
            st.stock_turn_wt,
            st.stock_turn_value,

            CASE
                WHEN c.class_combined = 'AA'
                 AND st.stock_turn_qty   >= 2.5
                 AND st.stock_turn_value >= 2.5
                 AND s.sellthrough_qty   >= 0.75
                 AND s.sellthrough_value >= 0.75
                 AND b.count_region      >= 10
                 AND b.count_loccode     >= 100
                THEN 'NOOS'

                WHEN c.class_combined IN ('AA','AB','BA','CA','AC')
                 AND st.stock_turn_qty   >= 2.0
                 AND st.stock_turn_value >= 2.0
                 AND s.sellthrough_qty   >= 0.50
                 AND s.sellthrough_value >= 0.50
                 AND b.count_region      >= 9
                 AND b.count_loccode     >= 100
                THEN 'BS'

                ELSE 'NONE'
            END AS noos_bs_tag

        FROM base_data b
        LEFT JOIN class_df c ON b.item_code = c.item_code
        LEFT JOIN sellthrough_df s
          ON b.item_code = s.item_code AND LOWER(b.mcluster) = s.mcluster
        LEFT JOIN stockturn_df st
          ON b.item_code = st.item_code AND LOWER(b.mcluster) = st.mcluster
        """

    # ---------- FINAL DATA (NOOS / BS TAG) ----------
    final_df = run_duckdb_query(con, final_sql)
    con.register("final_data", final_df.to_arrow())

    # ---------- FINAL DATA WITH REMARKS ----------
    final_with_remarks_sql = """
    SELECT
        f.*,
        a.attribute1 AS previous_attribute,

        CASE
            WHEN a.attribute1 = 'NOOS' AND f.noos_bs_tag = 'NOOS'
                THEN 'A1. Continue as NOOS'
            WHEN a.attribute1 IS NULL AND f.noos_bs_tag = 'NOOS'
                THEN 'A3. New addition in NOOS'
            WHEN a.attribute1 = 'BS' AND f.noos_bs_tag = 'NOOS'
                THEN 'A4. Change from BS to NOOS'
            WHEN a.attribute1 = 'SPL' AND f.noos_bs_tag = 'NOOS'
                THEN 'A5. Change from SPL to NOOS'
            WHEN a.attribute1 = 'MTO' AND f.noos_bs_tag = 'NOOS'
                THEN 'A6. Change from MTO to NOOS'

            WHEN a.attribute1 = 'BS' AND f.noos_bs_tag = 'BS'
                THEN 'B1. Continue as BS'
            WHEN a.attribute1 IS NULL AND f.noos_bs_tag = 'BS'
                THEN 'B4. New Addition in BS'
            WHEN a.attribute1 = 'NOOS' AND f.noos_bs_tag = 'BS'
                THEN 'B5. Change from NOOS to BS'
            WHEN a.attribute1 = 'SPL' AND f.noos_bs_tag = 'BS'
                THEN 'B6. Change from SPL to BS'
            WHEN a.attribute1 = 'MTO' AND f.noos_bs_tag = 'BS'
                THEN 'B7. Change from MTO to BS'

            WHEN a.attribute1 = 'NOOS' AND f.noos_bs_tag = 'NONE'
                THEN 'C. Remove from NOOS'
            WHEN a.attribute1 = 'BS' AND f.noos_bs_tag = 'NONE'
                THEN 'D. Remove from BV'
            WHEN a.attribute1 = 'SPL' AND f.noos_bs_tag = 'NONE'
                THEN 'E. Remove from SPL'
            WHEN a.attribute1 = 'MTO' AND f.noos_bs_tag = 'NONE'
                THEN 'F. Remove from MTO'
            WHEN a.attribute1 IS NULL AND f.noos_bs_tag = 'NONE'
                THEN 'G. Not Selected for Best Seller'

            ELSE 'UNCLASSIFIED'
        END AS remarks

    FROM final_data f
    LEFT JOIN attr_df a
        ON f.item_code = a.input
    """

    final_df = run_duckdb_query(con, final_with_remarks_sql)

    # ---------- SUMMARY (UNCHANGED LOGIC) ----------
    summary_df = run_duckdb_query(
        con,
        """
        SELECT
            SUM(CASE WHEN noos_bs_tag = 'NOOS' THEN 1 ELSE 0 END) AS noos,
            SUM(CASE WHEN noos_bs_tag = 'BS'   THEN 1 ELSE 0 END) AS BS
        FROM final_data
        """
    )

    summary = {
        "Noos": int(summary_df["noos"][0]),
        "BS": int(summary_df["BS"][0])
    }

    return final_df, summary

# =====================Distinct Needstate list=========================
def fetch_distinct_needstate_service(
    start_date: str,
    end_date: str,
    store_levels: list[str],
    cluster: str,
) -> list[str]:

    clusters = [cluster]

    query = get_distinct_needstate_query(
        start_date=start_date,
        end_date=end_date,
        store_levels=store_levels,
        clusters=clusters
    )

    df = run_polars_dataframe(query)
    if df.height == 0:
        return []

    return (
        df
        .select("needstate")
        .drop_nulls()
        .unique()
        .to_series()
        .to_list()
    )
