"""Fixed K28 request bytes shared with the disposable Superset process."""

import json


def query(dataset, kind):
    if type(dataset) is not int or dataset <= 0 or kind not in ("bar", "table"):
        raise ValueError("unsupported_draft")
    request = {
        "datasource": {"id": dataset, "type": "table"},
        "force": True,
        "result_format": "json",
        "result_type": "full",
        "queries": [
            {
                "columns": ["product_id", "inr_2025", "inr_2024"],
                "orderby": [["rank_order", True]],
                "row_limit": 6,
            }
        ],
        "form_data": {
            "viz_type": "echarts_timeseries_bar" if kind == "bar" else "table",
            "datasource": f"{dataset}__table",
            "query_mode": "raw",
        },
    }
    return json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
