import asyncio
import gzip
import unittest
from unittest.mock import patch

import polars as pl

from app.API.LogicTwoAPIList import (
    Logic2DownloadRequest,
    Logic2Request,
    download_logic2_data,
    get_logic2_data,
)
from app.SERVICES import LogicTwoService as service


class LogicTwoNeedstateTests(unittest.TestCase):
    def setUp(self):
        self.sales = pl.DataFrame(
            {
                "needstate": ["WOW_PJWS-WEDDING", "wow_pjws-occasion", "GENTS"],
                "catpb": ["cat"] * 3,
            }
        )
        self.args = ("2025-01-01", "2025-01-31", ["L1"], "frontstock", ["PLAIN"])

    def test_selected_needstates_reach_classification_together(self):
        for values, expected in [
            (
                ["WOW_PJWS-WEDDING", "WOW_PJWS-OCCASION"],
                ["WOW_PJWS-WEDDING", "wow_pjws-occasion"],
            ),
            (
                [" WOW_PJWS-WEDDING, wow_pjws-occasion "],
                ["WOW_PJWS-WEDDING", "wow_pjws-occasion"],
            ),
            (["WOW_PJWS-WEDDING"], ["WOW_PJWS-WEDDING"]),
            (["ALL"], ["WOW_PJWS-WEDDING", "wow_pjws-occasion", "GENTS"]),
        ]:
            with self.subTest(values=values):
                with (
                    patch.object(service, "get_dynamic_query_catpb_overall"),
                    patch.object(service, "run_polars_dataframe", return_value=self.sales),
                    patch.object(
                        service, "create_duckdb_session_polars", side_effect=RuntimeError("stop")
                    ) as create_session,
                    self.assertRaisesRegex(RuntimeError, "stop"),
                ):
                    service.fetch_logic2_final_data(*self.args, values)
                filtered = create_session.call_args.args[0]
                self.assertEqual(filtered["needstate"].to_list(), expected)

    def test_no_matching_needstate_returns_empty_api_response(self):
        payload = Logic2Request(
            start_date="2025-01-01",
            end_date="2025-01-31",
            store_levels=["L1"],
            stock_type="frontstock",
            mclusters=["PLAIN"],
            needstate=["MISSING", "OTHER"],
        )
        for sales in [self.sales, self.sales.head(0)]:
            with self.subTest(rows=sales.height):
                with (
                    patch.object(service, "get_dynamic_query_catpb_overall"),
                    patch.object(service, "run_polars_dataframe", return_value=sales),
                ):
                    result = get_logic2_data(payload)
                self.assertEqual(result["total_rows"], 0)
                self.assertEqual(result["cluster_bv_summary"], [])
                self.assertEqual(result["data"], [])

    def test_paginated_and_download_pipeline(self):
        sales = pl.DataFrame(
            {
                "item_code": ["item1", "item2", "item3"],
                "catpb": ["cat"] * 3,
                "prod_group": ["group"] * 3,
                "cfa": ["cfa"] * 3,
                "needstate": ["WOW_PJWS-WEDDING", "WOW_PJWS-OCCASION", "GENTS"],
                "sold_qty": [10] * 3,
                "sold_wt": [10.0] * 3,
                "sold_value": [100.0] * 3,
                "mcluster": ["plain"] * 3,
                "count_loccode": [100] * 3,
                "count_region": [10] * 3,
            }
        )
        stock = pl.DataFrame(
            {
                "item_code": ["item1", "item2"],
                "mcluster": ["plain"] * 2,
                "stock_qty": [1] * 2,
                "total_stock_wt": [1.0] * 2,
                "total_current_stock_value": [10.0] * 2,
            }
        )
        inventory = pl.DataFrame(
            {
                "item_code": ["item1", "item2"],
                "mcluster": ["plain"] * 2,
                "avg_inv_qty": [1] * 2,
                "avg_inv_wt": [1.0] * 2,
                "avg_inv_value": [10.0] * 2,
            }
        )
        data = {
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
            "store_levels": ["L1"],
            "stock_type": "frontstock",
            "mclusters": ["PLAIN"],
            "needstate": ["WOW_PJWS-WEDDING", "WOW_PJWS-OCCASION"],
        }
        for download in [False, True]:
            with self.subTest(download=download):
                with (
                    patch.object(service, "get_dynamic_query_catpb_overall"),
                    patch.object(service, "get_fg_front_query_logic2"),
                    patch.object(
                        service,
                        "get_avg_inventory_query_logic2",
                        return_value=("sql", 31),
                    ),
                    patch.object(
                        service,
                        "run_polars_dataframe",
                        side_effect=[sales, stock, inventory],
                    ),
                ):
                    if download:
                        response = download_logic2_data(Logic2DownloadRequest(**data))

                        async def read_body():
                            return b"".join([chunk async for chunk in response.body_iterator])

                        csv_data = gzip.decompress(asyncio.run(read_body())).decode()
                        self.assertIn("WOW_PJWS-WEDDING", csv_data)
                        self.assertIn("WOW_PJWS-OCCASION", csv_data)
                        self.assertNotIn("GENTS", csv_data)
                    else:
                        result = get_logic2_data(Logic2Request(**data))
                        self.assertEqual(result["total_rows"], 2)
                        self.assertEqual(
                            {row["needstate"] for row in result["data"]},
                            {"WOW_PJWS-WEDDING", "WOW_PJWS-OCCASION"},
                        )


if __name__ == "__main__":
    unittest.main()
