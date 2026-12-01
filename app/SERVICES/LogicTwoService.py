import polars as pl
from typing import Optional

from app.Logic.base_data_query import (
    get_dynamic_query_catpb_overall,
    get_fg_front_query_logic2,
    get_fg_front_backend_query_logic2,
    get_avg_inventory_query_logic2,
    get_distinct_needstate_query_catpb_overall
)

from app.Logic.itemLevel_calc import (
    run_sellthrough,
    run_stockturn
)

from app.Logic.catpblevelcalc import (
    run_catpb_sellthrough,
    run_catpb_stockturn
)

from app.db.data_utils import (
    run_polars_dataframe,
    create_duckdb_session_polars,
    run_duckdb_query
)
from app.SERVICES.needstate_filter import get_needstate_filter

from app.CORE.logger import get_logger

logger = get_logger("LOGIC_TWO_SERVICE")

# DEFAULT_CLUSTERS = ["PLAIN", "STUDDED"]


# ============================================================
# CATPB ABC + BS LOGIC (PURE POLARS | FULL OUTPUT)
# ============================================================
import logging

logger = logging.getLogger(__name__)

# ============================================================
# CATPB ABC + BS LOGIC (PURE POLARS | PIPELINE-ALIGNED)
import logging

logger = logging.getLogger(__name__)

# ============================================================
# CATPB ABC + BS LOGIC (PURE POLARS | FINAL FIXED)
# ============================================================
def apply_catpb_bs_logic(df: pl.DataFrame) -> pl.DataFrame:
    logger.info("Applying CATPB ABC + BS logic (FINAL – production safe)")

    # ------------------------------------------------------------------
    # STEP 0: ENSURE SAFE FLOAT COLUMNS FOR ABC ONLY
    # ------------------------------------------------------------------
    df = df.with_columns([
        pl.col("sold_qty").cast(pl.Float64),
        pl.col("sold_wt").cast(pl.Float64),
        pl.col("sold_value").cast(pl.Float64),

        pl.col("catpb_total_sold_qty").cast(pl.Float64),
        pl.col("catpb_total_sold_wt").cast(pl.Float64),
        pl.col("catpb_total_sold_value").cast(pl.Float64),
    ])

    # ------------------------------------------------------------------
    # STEP 1: QTY ABC (FLOAT SAFE)
    # ------------------------------------------------------------------
    df = (
        df.sort(["catpb", "sold_qty"], descending=[False, True])
        .with_columns(
            pl.col("sold_qty")
              .cum_sum()
              .over("catpb")
              .alias("catpb_cum_qty")
        )
        .with_columns(
            pl.when(pl.col("catpb_total_sold_qty") > 0)
              .then(pl.col("catpb_cum_qty") / pl.col("catpb_total_sold_qty"))
              .otherwise(0.0)
              .round(4)
              .alias("catpb_cum_share_qty")
        )
        .with_columns(
            pl.when(pl.col("catpb_cum_share_qty") <= 0.6).then(pl.lit("A"))
            .when(pl.col("catpb_cum_share_qty") <= 0.9).then(pl.lit("B"))
            .otherwise(pl.lit("C"))
            .alias("catpb_class_qty")
        )
    )

    # ------------------------------------------------------------------
    # STEP 2: WT ABC (FLOAT SAFE)
    # ------------------------------------------------------------------
    df = (
        df.sort(["catpb", "sold_wt"], descending=[False, True])
        .with_columns(
            pl.col("sold_wt")
              .cum_sum()
              .over("catpb")
              .alias("catpb_cum_wt")
        )
        .with_columns(
            pl.when(pl.col("catpb_total_sold_wt") > 0)
              .then(pl.col("catpb_cum_wt") / pl.col("catpb_total_sold_wt"))
              .otherwise(0.0)
              .round(4)
              .alias("catpb_cum_share_wt")
        )
        .with_columns(
            pl.when(pl.col("catpb_cum_share_wt") <= 0.6).then(pl.lit("A"))
            .when(pl.col("catpb_cum_share_wt") <= 0.9).then(pl.lit("B"))
            .otherwise(pl.lit("C"))
            .alias("catpb_class_wt")
        )
    )

    # ------------------------------------------------------------------
    # STEP 3: VALUE ABC (FLOAT SAFE)
    # ------------------------------------------------------------------
    df = (
        df.sort(["catpb", "sold_value"], descending=[False, True])
        .with_columns(
            pl.col("sold_value")
              .cum_sum()
              .over("catpb")
              .alias("catpb_cum_value")
        )
        .with_columns(
            pl.when(pl.col("catpb_total_sold_value") > 0)
              .then(pl.col("catpb_cum_value") / pl.col("catpb_total_sold_value"))
              .otherwise(0.0)
              .round(4)
              .alias("catpb_cum_share_value")
        )
        .with_columns(
            pl.when(pl.col("catpb_cum_share_value") <= 0.6).then(pl.lit("A"))
            .when(pl.col("catpb_cum_share_value") <= 0.9).then(pl.lit("B"))
            .otherwise(pl.lit("C"))
            .alias("catpb_class_value")
        )
    )

    # ------------------------------------------------------------------
    # STEP 4: 1.2x THRESHOLDS (DECIMAL SAFE – NO DIVISION)
    # ------------------------------------------------------------------
    df = df.with_columns([
        (pl.col("catpb_stock_turn_wt") * 1.2).alias("catpb_stock_turn_wt_1_2x"),
        (pl.col("catpb_stock_turn_value") * 1.2).alias("catpb_stock_turn_value_1_2x"),
        (pl.col("catpb_sellthrough_wt") * 1.2).alias("catpb_sellthrough_wt_1_2x"),
        (pl.col("catpb_sellthrough_value") * 1.2).alias("catpb_sellthrough_value_1_2x"),
    ])

    # ------------------------------------------------------------------
    # STEP 5: COMBINED CLASS
    # ------------------------------------------------------------------
    df = df.with_columns(
        pl.when(pl.col("mcluster").str.to_uppercase() == "PLAIN")
          .then(pl.concat_str([pl.col("catpb_class_wt"), pl.col("catpb_class_qty")]))
        .otherwise(pl.concat_str([pl.col("catpb_class_value"), pl.col("catpb_class_qty")]))
        .alias("catpb_class_combined")
    )
    df = df.with_columns(
    pl.when(
        # ---------------- NOOS : PLAIN ----------------
        (pl.col("mcluster").str.to_uppercase() == "PLAIN") &
        (pl.col("stock_turn_wt") >= pl.col("catpb_stock_turn_wt_1_2x")) &
        (pl.col("sellthrough_wt") >= pl.col("catpb_sellthrough_wt_1_2x")) &
        (pl.col("catpb_class_wt") == "A") &
        (pl.col("catpb_class_qty") == "A")
    )
    .then(pl.lit("NOOS"))

    .when(
        # ---------------- NOOS : STUDDED ----------------
        (pl.col("mcluster").str.to_uppercase() != "PLAIN") &
        (pl.col("stock_turn_value") >= pl.col("catpb_stock_turn_value_1_2x")) &
        (pl.col("sellthrough_value") >= pl.col("catpb_sellthrough_value_1_2x")) &
        (pl.col("catpb_class_value") == "A") &
        (pl.col("catpb_class_qty") == "A")
    )
    .then(pl.lit("NOOS"))

    .when(
        # ---------------- BS : PLAIN (XOR logic) ----------------
        (pl.col("mcluster").str.to_uppercase() == "PLAIN") &
        (pl.col("stock_turn_wt") >= pl.col("catpb_stock_turn_wt_1_2x")) &
        (pl.col("sellthrough_wt") >= pl.col("catpb_sellthrough_wt_1_2x")) &
        (
            (pl.col("catpb_class_wt") == "A") ^
            (pl.col("catpb_class_qty") == "A")
        )
    )
    .then(pl.lit("BS"))

    .when(
        # ---------------- BS : STUDDED (XOR logic) ----------------
        (pl.col("mcluster").str.to_uppercase() != "PLAIN") &
        (pl.col("stock_turn_value") >= pl.col("catpb_stock_turn_value_1_2x")) &
        (pl.col("sellthrough_value") >= pl.col("catpb_sellthrough_value_1_2x")) &
        (
            (pl.col("catpb_class_value") == "A") ^
            (pl.col("catpb_class_qty") == "A")
        )
    )
    .then(pl.lit("BS"))

    .otherwise(pl.lit("NON-BS"))
    .alias("BS_tag")
)
    
    return df
    
def fetch_logic2_final_data(
    start_date: str,
    end_date: str,
    store_levels: list[str],
    stock_type: str,
    mclusters: list[str],
    needstate: list[str]
) -> tuple[pl.DataFrame, pl.DataFrame | None]:

    logger.info("Starting Logic-2 FINAL pipeline")

    mclusters = [c.strip().upper() for c in mclusters]

    # ---------------- BASE ----------------
    base_df = run_polars_dataframe(
        get_dynamic_query_catpb_overall(
            start_date,
            end_date,
            store_levels,
            mclusters
        )
    )

    if base_df.is_empty():
        return base_df, None

    # ---------------- NEEDSTATE FILTER ----------------
    ns_values = get_needstate_filter(needstate)
    if ns_values is not None:
        logger.info(f"Applying Logic-2 needstate filter: {ns_values}")

        base_df = base_df.filter(pl.col("needstate").str.to_uppercase().is_in(ns_values))

        if base_df.is_empty():
            logger.warning(f"Logic-2: no data after needstate filter: {ns_values}")
            return base_df, None

    # ---------------- CATPB NORMALIZATION ----------------
    base_df = base_df.with_columns(
        pl.col("catpb")
        .cast(pl.Utf8)
        .fill_null("UNKNOWN_CATPB")
        .str.strip_chars()
        .str.to_uppercase()
        .alias("catpb")
    )

    con = create_duckdb_session_polars(base_df)
    con.register("base_data", base_df.to_arrow())
    con.register("catpb_base", base_df.to_arrow())

    # ---------------- FG / AVG ----------------
    stock_type = stock_type.lower().strip()

    if stock_type == "frontstock":
        fg_sql = get_fg_front_query_logic2(start_date, end_date, mclusters)
        avg_inventory_sql, day_count = get_avg_inventory_query_logic2(
            start_date, end_date, mclusters, True
        )
    else:
        fg_sql = get_fg_front_backend_query_logic2(start_date, end_date, mclusters)
        avg_inventory_sql, day_count = get_avg_inventory_query_logic2(
            start_date, end_date, mclusters, False
        )

    con.register("fg_stock", run_polars_dataframe(fg_sql).to_arrow())
    con.register("avg_inventory", run_polars_dataframe(avg_inventory_sql).to_arrow())

    # ---------------- ITEM METRICS ----------------
    con.register("sellthrough_df", run_sellthrough(con).to_arrow())
    con.register("stockturn_df", run_stockturn(con, day_count).to_arrow())

    # ---------------- CATPB METRICS ----------------
    catpb_sell = (
        run_catpb_sellthrough(con, stock_type)
        .with_columns(pl.col("catpb").str.strip_chars().str.to_uppercase())
    )

    catpb_turn = (
        run_catpb_stockturn(con, day_count)
        .with_columns(pl.col("catpb").str.strip_chars().str.to_uppercase())
    )

    con.register("catpb_sell", catpb_sell.to_arrow())
    con.register("catpb_turn", catpb_turn.to_arrow())

    # ---------------- FINAL MERGE ----------------
    final_sql = """
    SELECT
        b.*,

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

        cs.catpb_total_sold_qty,
        cs.catpb_total_sold_wt,
        cs.catpb_total_sold_value,
        cs.catpb_sellthrough_qty,
        cs.catpb_sellthrough_wt,
        cs.catpb_sellthrough_value,
        ct.catpb_total_avg_inv_qty,
        ct.catpb_total_avg_inv_wt,
        ct.catpb_total_avg_inv_value,
        ct.catpb_stock_turn_qty,
        ct.catpb_stock_turn_wt,
        ct.catpb_stock_turn_value

    FROM base_data b
    LEFT JOIN sellthrough_df s
        ON b.item_code = s.item_code
       AND LOWER(b.mcluster) = s.mcluster
    LEFT JOIN stockturn_df st
        ON b.item_code = st.item_code
       AND LOWER(b.mcluster) = st.mcluster
    LEFT JOIN catpb_sell cs
        ON b.catpb = cs.catpb
    LEFT JOIN catpb_turn ct
        ON b.catpb = ct.catpb
    """

    final_df = run_duckdb_query(con, final_sql)

    # ---------------- BS LOGIC ----------------
    final_df = apply_catpb_bs_logic(final_df)

    # ============================================================
    # ✅ SAFE CLUSTER-WISE BS COUNT (NO FEATURE CHANGE)
    # ============================================================
    cluster_BS_noos_summary = (
        final_df
        .with_columns(pl.col("mcluster").str.to_uppercase())
        .filter(pl.col("BS_tag").is_in(["NOOS", "BS"]))
        .group_by(["mcluster", "BS_tag"])
        .agg(pl.len().alias("count"))
        .pivot(
            "BS_tag",
            values="count",
            index="mcluster"
        )
    )

    # 🔑 Ensure both columns always exist
    if "BS" not in cluster_BS_noos_summary.columns:
        cluster_BS_noos_summary = cluster_BS_noos_summary.with_columns(pl.lit(0).alias("BS"))

    if "NOOS" not in cluster_BS_noos_summary.columns:
        cluster_BS_noos_summary = cluster_BS_noos_summary.with_columns(pl.lit(0).alias("NOOS"))

    cluster_BS_noos_summary = (
        cluster_BS_noos_summary
        .with_columns(
            (pl.col("BS") + pl.col("NOOS")).alias("BS_NOOS_TOTAL")
        )
    )

    logger.info("FINAL dataset ready | rows=%s", final_df.height)

    return final_df, cluster_BS_noos_summary

def fetch_distinct_needstate_service_catpb_overall(
    start_date: str,
    end_date: str,
    store_levels: list[str],
    mclusters: list[str],
) -> list[str]:

    query = get_distinct_needstate_query_catpb_overall(
        start_date=start_date,
        end_date=end_date,
        store_levels=store_levels,
        mclusters=mclusters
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
