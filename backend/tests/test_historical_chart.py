import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.encoders import jsonable_encoder

from backend.errors import ProviderError
from backend.services.historical_service import HistoricalService


def analyze(candles):
    get_candles = AsyncMock(return_value=candles)
    service = HistoricalService(SimpleNamespace(get_candles=get_candles))
    result = asyncio.run(service.analyze("AAPL"))
    get_candles.assert_awaited_once()
    return jsonable_encoder(result)


def test_daily_chart_pairs_dates_before_sorting_and_uses_same_closes_as_statistics():
    start = int(datetime(2025, 1, 2, tzinfo=UTC).timestamp())
    result = analyze({
        "s": "ok",
        "t": [start + i * 86400 for i in reversed(range(22))],
        "c": list(reversed(range(100, 122))),
    })
    assert result["prices"][0] == {"date": "2025-01-02", "close": 100}
    assert result["prices"][-1] == {"date": "2025-01-23", "close": 121}
    assert result["latest_close"] == 121
    assert result["returns"]["one_month"] == 21
    assert result["observations"] == len(result["prices"]) == 22


def test_undated_series_does_not_invent_dates():
    result = analyze({"s": "ok", "c": [100, 102]})
    assert result["prices"] == []
    assert result["latest_close"] == 102


@pytest.mark.parametrize(
    "candles",
    [
        {"t": [1, 2], "c": [100, 102]},  # duplicate UTC day
        {"t": [1], "c": [100, 102]},
        {"t": [None], "c": [100]},
        {"t": [1], "c": [0]},
        {"t": [1], "c": [float("nan")]},
        {"t": [1], "c": [None]},
    ],
)
def test_corrupt_series_is_not_charted(candles):
    with pytest.raises(ProviderError) as error:
        analyze({"s": "ok", **candles})
    assert error.value.status_code == 502


def test_missing_history_is_still_not_found():
    with pytest.raises(ProviderError) as error:
        analyze({"s": "no_data"})
    assert error.value.status_code == 404
