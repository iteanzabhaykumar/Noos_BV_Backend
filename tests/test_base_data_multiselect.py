import unittest
from unittest.mock import MagicMock, patch

import polars as pl

from app.SERVICES import base_data_service


class NeedstateMultiselectTests(unittest.TestCase):
    def setUp(self):
        self.sales = pl.DataFrame(
            {"needstate": ["WOW_GK-WEDDING", "everyday_t", "GENTS", None]}
        )
        self.args = ("2025-01-01", "2025-01-31", ["L1"], "plain", "frontstock")

    def fetch(self, values):
        with (
            patch.object(base_data_service, "get_base_sales_query"),
            patch.object(base_data_service, "get_fg_front_query"),
            patch.object(
                base_data_service, "get_avg_inventory_query", return_value=("sql", 31)
            ),
            patch.object(
                base_data_service,
                "run_polars_dataframe",
                side_effect=[self.sales, pl.DataFrame(), pl.DataFrame()],
            ),
            patch.object(
                base_data_service, "create_duckdb_session_polars", return_value=MagicMock()
            ),
            patch.object(pl.DataFrame, "to_arrow", return_value=MagicMock()),
        ):
            return base_data_service.fetch_base_data_service(*self.args, values)

    def test_multiple_values_match_any_selected_needstate(self):
        for values in [
            ["WOW_GK-WEDDING,EVERYDAY_T"],
            ["WOW_GK-WEDDING", "EVERYDAY_T"],
            [" wow_gk-wedding, EVERYDAY_T ", "MISSING"],
        ]:
            with self.subTest(values=values):
                result, _, _ = self.fetch(values)
                self.assertEqual(
                    result["needstate"].to_list(), ["WOW_GK-WEDDING", "everyday_t"]
                )

    def test_single_value_and_unfiltered_options(self):
        for values, expected in [
            (["WOW_GK-WEDDING"], ["WOW_GK-WEDDING"]),
            ([], ["WOW_GK-WEDDING", "everyday_t", "GENTS", None]),
            (["ALL"], ["WOW_GK-WEDDING", "everyday_t", "GENTS", None]),
            ([" ", ""], ["WOW_GK-WEDDING", "everyday_t", "GENTS", None]),
            (["ALL", "GENTS"], ["GENTS"]),
        ]:
            with self.subTest(values=values):
                result, _, _ = self.fetch(values)
                self.assertEqual(result["needstate"].to_list(), expected)

    def test_no_match_returns_empty_classification_summary(self):
        for values in [["MISSING,OTHER"], [","]]:
            with self.subTest(values=values):
                with (
                    patch.object(base_data_service, "get_base_sales_query"),
                    patch.object(
                        base_data_service, "run_polars_dataframe", return_value=self.sales
                    ),
                    patch.object(
                        base_data_service, "create_duckdb_session_polars"
                    ) as create_session,
                ):
                    result, summary = base_data_service.fetch_base_with_classification(
                        *self.args, values
                    )
                self.assertTrue(result.is_empty())
                self.assertEqual(summary, {"Noos": 0, "BS": 0})
                create_session.assert_not_called()

    def test_classification_with_multiple_needstates(self):
        sales = pl.DataFrame(
            {
                "item_code": ["item1", "item2", "item3"],
                "catpb": ["cat"] * 3,
                "prod_group": ["group"] * 3,
                "cfa": ["cfa"] * 3,
                "needstate": ["WOW_GK-WEDDING", "EVERYDAY_T", "GENTS"],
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
        attributes = pl.DataFrame({"input": ["item1"], "attribute1": ["NOOS"]})
        with (
            patch.object(base_data_service, "get_base_sales_query"),
            patch.object(base_data_service, "get_fg_front_query"),
            patch.object(
                base_data_service, "get_avg_inventory_query", return_value=("sql", 31)
            ),
            patch.object(
                base_data_service,
                "run_polars_dataframe",
                side_effect=[sales, stock, inventory, attributes],
            ),
        ):
            result, summary = base_data_service.fetch_base_with_classification(
                *self.args, ["WOW_GK-WEDDING,EVERYDAY_T"]
            )
        self.assertEqual(
            set(result["needstate"].to_list()), {"WOW_GK-WEDDING", "EVERYDAY_T"}
        )
        self.assertEqual(set(summary), {"Noos", "BS"})


if __name__ == "__main__":
    unittest.main()
