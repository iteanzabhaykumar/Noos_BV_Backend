# app/db/data_utils.py

import os
import time
import psycopg2
import duckdb
import polars as pl
import logging
import sys


# ===================== LOGGER SETUP =====================

logger = logging.getLogger("DATA_UTILS")
logger.setLevel(logging.INFO)

handler = logging.StreamHandler(sys.stdout)
formatter = logging.Formatter(
    "[%(asctime)s] [%(levelname)s] %(message)s",
    "%Y-%m-%d %H:%M:%S"
)
handler.setFormatter(formatter)

if not logger.handlers:
    logger.addHandler(handler)


# ===================== ENV (READ ONLY) =====================
# .env MUST be loaded in main.py (once)

RS_USER = os.getenv("RS_USER")
RS_PASSWORD = os.getenv("RS_PASSWORD")
RS_HOST = os.getenv("RS_HOST")
RS_PORT = os.getenv("RS_PORT")
RS_DB = os.getenv("RS_DB")

logger.info("ENV CHECK | "
            f"RS_USER={RS_USER} | "
            f"RS_HOST={RS_HOST} | "
            f"RS_PORT={RS_PORT} | "
            f"RS_DB={RS_DB}")


# ===================== REDSHIFT → POLARS =====================

def run_polars_dataframe(query: str) -> pl.DataFrame:
    """
    Execute SQL on Redshift using psycopg2
    and return Polars DataFrame.
    """

    if not all([RS_USER, RS_PASSWORD, RS_HOST, RS_PORT, RS_DB]):
        raise RuntimeError("Redshift environment variables are not fully set")

    logger.info("Connecting to Redshift (psycopg2)")

    start_time = time.time()

    conn = psycopg2.connect(
        host=RS_HOST,
        port=RS_PORT,
        dbname=RS_DB,
        user=RS_USER,
        password=RS_PASSWORD
    )

    logger.info("Redshift connection established")

    try:
        cursor = conn.cursor()

        logger.info("Executing Redshift query")
        cursor.execute(query)

        colnames = [desc[0] for desc in cursor.description]
        rows = cursor.fetchall()

        elapsed = round(time.time() - start_time, 2)
        logger.info(
            f"Redshift query completed | rows={len(rows):,} | time={elapsed}s"
        )

        # Convert to Polars (explicit row orientation)
        df = pl.DataFrame(rows, schema=colnames, orient="row")

        # LOG DATA VOLUME + SAMPLE
        logger.info(f"Total rows fetched from Redshift: {df.height:,}")
        logger.info("Sample 2 rows from Redshift result:")
        logger.info(f"\n{df.head(2)}")

        return df

    finally:
        cursor.close()
        conn.close()
        logger.info("Redshift connection closed")


# ===================== DUCKDB =====================

def create_duckdb_session_polars(df: pl.DataFrame):
    """
    Register Polars DataFrame into DuckDB using Arrow (zero-copy).
    """

    logger.info("Registering DataFrame into DuckDB")
    start_time = time.time()

    con = duckdb.connect()
    con.register("base_data", df.to_arrow())

    elapsed = round(time.time() - start_time, 3)
    logger.info(f"DuckDB registration completed in {elapsed}s")

    return con

def run_duckdb_query(con, query: str) -> pl.DataFrame:
    logger.info("Executing DuckDB query")
    start = time.time()

    df = con.sql(query).pl()

    elapsed = round(time.time() - start, 3)
    logger.info(f"DuckDB query completed | rows={df.height:,} | time={elapsed}s")

    return df
