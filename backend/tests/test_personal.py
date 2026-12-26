from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.config import settings
from backend.database import SessionLocal
from backend.errors import AppError, ProviderError
from backend.main import create_app
from backend.models import PlaidItem
from backend.services import windows_profile as windows
from backend.services.holdings_import import parse_holdings_csv
from backend.services.plaid_service import plaid_service
from backend.services.portfolio_service import portfolio_service
from backend.services.screening_service import screening_service
from backend.services.security_service import create_access_token, encrypt_secret
from backend.tests.test_screener import FakeMarketData, make_metrics

ORIGIN = "http://127.0.0.1:3000"
OPEN = "/auth/windows-session"
HOLDINGS = "/personal/holdings"
ACTIVITY = (
    "Activity Date,Process Date,Settle Date,Instrument,Description,"
    "Trans Code,Quantity,Price,Amount\n"
)
EXAMPLE = (
    ACTIVITY
    + '2/5/2025,,,TEST,"An equity\nClass A",Sell,0.25S,$100,$25\n'
    + '2/3/2025,,,TEST,Dividend,CDIV,,,$1\n'
    + '2/2/2025,,,TEST,First,Buy,1.25,$100,($125)\n'
    + 'This report is for informational purposes only.\n'
)
TODAY = date.today().isoformat()


def test_stock_activity_is_sorted_and_has_no_invented_market_value():
    assert parse_holdings_csv(EXAMPLE) == {
        "source": "activity",
        "holdings": [{"ticker": "TEST", "shares": "1", "price": None}],
    }


def test_fractional_shares_and_optional_prices():
    data = parse_holdings_csv('\ufeffSymbol,Quantity,Price\r\nabc,.0001,"$1,200.07"\r\nBRK.B,2')
    assert data["holdings"] == [
        {"ticker": "ABC", "shares": "0.0001", "price": "1200.07"},
        {"ticker": "BRK.B", "shares": "2", "price": None},
    ]


@pytest.mark.parametrize("csv", [
    "", "Ticker,Shares\nBAD,NaN", "Ticker,Shares\nTEST,1\ntest,2",
    "Ticker,Shares\n=1+2,1", "Ticker,Shares\nABC,-1", "Ticker,Shares,Price\nTEST,1,0",
    "Ticker,Shares\nABC,1\nDEF,inf", "Ticker,Shares\nABC,1.2.3",
    ACTIVITY + "1/1/2025,,,ABC,Transfer,ACATS,10,,",
    ACTIVITY + "1/1/2025,,,ABC,Option exercise,Buy,10,,",
    ACTIVITY + "1/1/2025,,,ABC,Option,BTO,10,,",
    ACTIVITY + "1/1/2025,,,ABC,Split,SPL,10,,",
    ACTIVITY + "1/1/2025,,,ABC,Incomplete,Sell,10,,",
    ACTIVITY + "1/1/2025,,,ABC,Buy,Buy,1,,\n" * 2,
    ACTIVITY + "1/1/2027,,,ABC,Future,Buy,1,,",
])
def test_invalid_or_incomplete_import_fails_as_a_unit(csv):
    with pytest.raises(AppError) as error:
        parse_holdings_csv(csv, as_of=date(2025, 12, 31))
    assert error.value.status_code == 422


@pytest.fixture
def desktop(tmp_path: Path, monkeypatch):
    # Use the real DPAPI on Windows. Keep API tests portable in the Linux CI job.
    if windows.os.name != "nt":
        cipher = Fernet(Fernet.generate_key())
        monkeypatch.setattr(
            windows, "_windows_data",
            lambda data, protect: cipher.encrypt(data) if protect else cipher.decrypt(data),
        )
    profile = windows.WindowsProfile(tmp_path)
    monkeypatch.setattr("backend.main.desktop_available", lambda: True)
    app = create_app()
    app.dependency_overrides[windows.windows_profile] = lambda: profile
    with TestClient(
        app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 38001),
        headers={"Origin": ORIGIN},
    ) as client:
        yield client, profile


def authenticate(client, code):
    response = client.post(OPEN, json={"code": code})
    assert response.status_code == 200
    data = response.json()
    return {"Authorization": "Bearer " + data["access_token"]}, data["resume_code"]


def test_desktop_exposes_only_the_windows_session_and_profile(desktop):
    client, _ = desktop
    schema = client.get("/openapi.json").json()
    assert {path for path in schema["paths"] if path.startswith("/auth/")} == {
        "/auth/me", OPEN, OPEN + "/end",
    }
    schemes = schema["components"]["securitySchemes"]
    assert list(schemes.values()) == [{"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}]
    for path in ("/auth/register", "/auth/login", "/auth/token"):
        assert client.post(path).status_code == 404


def test_desktop_cannot_be_opened_by_origin_or_email_alone(desktop):
    client, profile = desktop
    assert client.get(HOLDINGS).status_code == 401
    assert client.get("/watchlist").status_code == 401
    code = profile.launch()
    assert client.post(OPEN, json={"code": "a" * 43}).status_code == 401
    assert client.post(OPEN, headers={"Origin": "https://example.com"},
                       json={"code": code}).status_code == 403
    auth, resume = authenticate(client, code)
    assert client.post(OPEN, json={"code": code}).status_code == 401
    ordinary = {"Authorization": "Bearer " + create_access_token(profile.user_id())}
    assert client.get(HOLDINGS, headers=ordinary).status_code == 401
    assert client.get("/auth/me", headers=ordinary).status_code == 401
    assert client.get("/watchlist", headers=ordinary).status_code == 401
    assert client.get("/auth/me", headers=auth).json()["id"] == profile.user_id()
    assert client.get("/watchlist", headers=auth).status_code == 200
    fresh, next_resume = authenticate(client, resume)
    assert client.post(OPEN, json={"code": resume}).status_code == 401
    assert client.get("/auth/me", headers=auth).status_code == 401
    assert client.get(HOLDINGS, headers=fresh).status_code == 204
    assert client.post(OPEN + "/end", json={"code": next_resume}).status_code == 204
    assert client.get(HOLDINGS, headers=fresh).status_code == 401
    assert client.get("/watchlist", headers=fresh).status_code == 401


def test_single_server_origin_and_browser_reads(desktop):
    client, profile = desktop
    client.headers["Origin"] = "http://127.0.0.1:8000"
    auth, resume = authenticate(client, profile.launch())
    del client.headers["Origin"]
    assert client.get(HOLDINGS, headers=auth).status_code == 403
    auth["Sec-Fetch-Site"] = "same-origin"
    assert client.get(HOLDINGS, headers=auth).status_code == 204
    assert client.post(OPEN, headers=auth, json={"code": resume}).status_code == 403
    auth["Origin"] = "https://example.invalid"
    assert client.get(HOLDINGS, headers=auth).status_code == 403


def test_expired_desktop_code_is_refused(desktop, monkeypatch):
    client, profile = desktop
    with monkeypatch.context() as earlier:
        earlier.setattr(windows.time, "time", lambda: 0)
        code = profile.launch()
    assert client.post(OPEN, json={"code": code}).status_code == 401


def test_robinhood_link_refresh_reopen_and_revoke(desktop, monkeypatch):
    """Exercise a real desktop session and DB without contacting Plaid, Finnhub or AI."""
    client, profile = desktop
    production = replace(settings, plaid_environment="production")
    monkeypatch.setattr("backend.routes.personal.settings", production)
    monkeypatch.setattr("backend.services.plaid_connections.settings", production)
    check = AsyncMock(return_value=["ins_rh"])
    create = AsyncMock(return_value="link-example")
    token = "access-production-private"
    exchange = AsyncMock(return_value={"access_token": token, "item_id": "item-rh"})
    revoke = AsyncMock()
    unavailable = ProviderError("plaid_holdings_error", "private error", 502)
    holdings = AsyncMock(side_effect=[unavailable, {
        "item": {"institution_id": "ins_rh", "institution_name": "Robinhood"},
        "securities": [{"security_id": "s", "ticker_symbol": "TEST", "type": "equity"}],
        "holdings": [{"security_id": "s", "quantity": 1.125, "institution_value": 112.50}],
    }])
    for method, mock in {
        "check_robinhood": check, "create_link_token": create,
        "exchange_public_token": exchange, "remove_item": revoke, "get_holdings": holdings,
    }.items():
        monkeypatch.setattr(plaid_service, method, mock)
    metrics = AsyncMock(return_value={"ticker": "TEST", "pe_ratio": 15})
    ai = AsyncMock()
    monkeypatch.setattr(portfolio_service.market_data, "get_clean_metrics", metrics)
    monkeypatch.setattr(portfolio_service.market_data, "get_company_profile", AsyncMock(
        return_value={"finnhubIndustry": "Technology"}
    ))
    monkeypatch.setattr(portfolio_service.ai, "explain_portfolio", ai)

    link = "/create_link_token?robinhood=true"
    assert client.post(link).status_code == 401
    check.assert_not_awaited()
    auth, resume = authenticate(client, profile.launch())
    with SessionLocal() as db:
        db.add(PlaidItem(
            user_id=profile.user_id(), plaid_item_id="item-sandbox", institution_name="Robinhood",
            encrypted_access_token=encrypt_secret("access-sandbox-test"),
        ))
        db.commit()
    assert client.get("/plaid/connections", headers=auth).json() == []
    assert client.post(link, headers=auth).json() == {
        "link_token": "link-example", "institution_ids": ["ins_rh"],
    }
    create.assert_awaited_once_with(profile.user_id())
    invalid = client.post("/exchange_public_token", headers=auth, json={
        "public_token": ["sensitive-example"],
    })
    assert invalid.status_code == 422 and "sensitive-example" not in invalid.text
    exchange.assert_not_awaited()
    linked = client.post("/exchange_public_token", headers=auth, json={
        "public_token": "public-example", "institution_id": "ins_rh",
        "institution_name": "Robinhood",
    })
    assert linked.status_code == 201 and token not in linked.text
    connection = linked.json()["id"]
    with SessionLocal() as db:
        assert token not in db.get(PlaidItem, connection).encrypted_access_token
    assert client.post(link, headers=auth).status_code == 409
    create.assert_awaited_once()
    failed = client.get("/portfolio_analysis", headers=auth)
    assert failed.status_code == 502 and "private error" not in failed.text
    reopened = client.post(OPEN, json={"code": resume}).json()
    assert reopened["plaid_connected"] and reopened["plaid_robinhood_connected"]
    assert reopened["plaid_environment"] == "production"
    fresh = {"Authorization": "Bearer " + reopened["access_token"]}
    response = client.get("/portfolio_analysis", headers=fresh)
    assert response.status_code == 200 and token not in response.text
    summary = response.json()
    assert summary["total_value"] == 112.5 and summary["failed_connections"] == 0
    assert summary["holdings"][0]["shares"] == 1.125
    assert summary["holdings"][0]["analysis"]["score"]["overall_score"] == 100
    assert [call.args for call in holdings.await_args_list] == [(token,), (token,)]
    metrics.assert_awaited_once_with("TEST")
    ai.assert_not_awaited()
    assert client.get(HOLDINGS, headers=fresh).status_code == 204
    path = f"/plaid/connections/{connection}?revoke=true"
    assert client.delete(path, headers=auth).status_code == 401
    revoke.assert_not_awaited()
    revoke.side_effect = ProviderError("plaid_remove_failed", "Try again", 502)
    assert client.delete(path, headers=fresh).status_code == 502
    remaining = client.get("/plaid/connections", headers=fresh).json()
    assert remaining[0]["connection_status"] == "active"
    revoke.side_effect = None
    assert client.delete(path, headers=fresh).status_code == 204
    revoke.assert_awaited_with(token)
    with SessionLocal() as db:
        assert db.get(PlaidItem, connection) is None
        assert db.scalar(select(PlaidItem).where(PlaidItem.plaid_item_id == "item-sandbox"))
    assert not client.post(OPEN, json={"code": reopened["resume_code"]}).json()["plaid_connected"]


def test_profile_can_reopen_research_after_closing_the_original_session(desktop, monkeypatch):
    client, profile = desktop
    market = FakeMarketData({"AAA": make_metrics("AAA", pe_ratio=35)})
    monkeypatch.setattr(screening_service, "market_data", market)
    auth, resume = authenticate(client, profile.launch())
    body = {"tickers": ["AAA"], "max_pe_ratio": 30}
    result = client.post("/screen", json=body, headers=auth).json()
    url = f"/scan_history/{result['scan_id']}"
    assert client.post(OPEN + "/end", json={"code": resume}).status_code == 204
    assert client.get(url, headers=auth).status_code == 401
    fresh, _ = authenticate(client, profile.launch())
    summary, = client.get("/scan_history", headers=fresh).json()
    assert summary["has_snapshot"] and summary["id"] == result["scan_id"]
    observation, = client.get(url, headers=fresh).json()["observations"]
    assert observation["status"] == "rejected"
    assert observation["metrics"]["pe_ratio"] == 35
    assert market.requests == ["AAA"]


def test_preview_confirm_replace_reopen_and_remove(desktop):
    client, profile = desktop
    auth, _ = authenticate(client, profile.launch())
    body = {"csv": "Ticker,Shares,Price\nEXAMPLE,2.5001,20\nABC,1,7.10", "as_of": TODAY}
    preview = client.post(HOLDINGS + "/preview", json=body, headers=auth)
    assert preview.status_code == 200
    assert preview.json()["total_value"] == "57.1020"
    assert not profile.holdings.exists()
    assert client.post(HOLDINGS, json=body, headers=auth).json() == preview.json()
    assert b"EXAMPLE" not in profile.holdings.read_bytes()
    new_auth, _ = authenticate(client, profile.launch())
    assert client.get(HOLDINGS, headers=new_auth).json() == preview.json()
    for bad in [
        {"csv": EXAMPLE},
        {"csv": "Ticker,Shares\nABC,-1"},
        {"as_of": (date.today() + timedelta(days=1)).isoformat()},
        {"as_of": "invalid"},
    ]:
        error = client.post(HOLDINGS, json=body | bad, headers=new_auth)
        assert error.status_code == 422
        assert "EXAMPLE" not in error.text
    assert client.get(HOLDINGS, headers=new_auth).json() == preview.json()
    activity = {**body, "csv": EXAMPLE, "confirm_activity": True}
    saved = client.post(HOLDINGS, headers=new_auth, json=activity)
    assert saved.status_code == 200
    assert saved.json()["total_value"] is None
    assert saved.json()["holdings"][0]["price"] is None
    assert client.delete(HOLDINGS, headers=new_auth).status_code == 204
    assert client.get(HOLDINGS, headers=new_auth).status_code == 204


def test_native_window_rotates_and_revokes_without_browser_credentials(desktop, monkeypatch):
    from unittest.mock import Mock

    from backend.services.desktop_session import NativeWindow
    from backend.services.finnhub_service import finnhub_service

    client, profile = desktop
    quote = AsyncMock(return_value={"c": 125})
    monkeypatch.setattr(finnhub_service, "get_quote", quote)
    native = NativeWindow(profile.ensure_identity())
    client.app.state.native = native
    origin = "http://127.0.0.1:8000"
    path = "/auth/native-session"
    client.headers["Origin"] = origin

    def attached(url, method="POST", source=origin):
        request = Mock(Method=method, Uri=url)
        request.Headers.GetHeader.return_value = source
        headers = {}
        request.Headers.SetHeader.side_effect = headers.__setitem__
        native.attach(request, origin)
        return headers

    assert not attached(origin + "/watchlist")
    assert not attached("https://example.invalid" + path)
    assert not attached(origin + path, source=ORIGIN)
    assert not attached(origin + path, method="GET")
    assert client.post(path).status_code == 204
    assert client.get("/stock/AAPL").status_code == 401
    quote.assert_not_awaited()
    assert client.post("/screen", json={"tickers": ["AAPL"]}).status_code == 401
    assert client.get("/demo/portfolio_analysis?include_ai=true").status_code == 401
    assert client.get("/health").status_code == 200
    assert client.post(path, headers={"X-Aether-Window": "invalid"}).status_code == 401
    assert client.post(OPEN, json={"code": "a" * 43}).status_code == 403
    first = attached(origin + path)
    assert client.post(path, headers={**first, "Origin": ORIGIN}).status_code == 403
    data = client.post(path, headers=first).json()
    assert data["expires_at"] > 0
    assert data["profile"]["id"] == profile.user_id()
    assert "resume_code" not in data and "password_hash" not in data["profile"]
    assert not (profile.directory / "launch.dat").exists()
    auth = {"Authorization": "Bearer " + data["access_token"]}
    assert client.get("/stock/aapl", headers=auth).json()["price"] == 125
    quote.assert_awaited_once_with("AAPL")
    assert client.get("/watchlist", headers=auth).status_code == 200
    assert client.post(path, headers=first).status_code == 401
    second = client.post(path, headers=attached(origin + path)).json()
    assert client.get("/watchlist", headers=auth).status_code == 401
    fresh = {"Authorization": "Bearer " + second["access_token"]}
    assert client.post(path + "/end").status_code == 204
    assert client.get(HOLDINGS, headers=fresh).status_code == 204
    logout = attached(origin + path + "/end")
    assert not attached(origin + path)
    # No HTTP logout has reached the server yet. The native hook already revoked it.
    assert client.get("/watchlist", headers=fresh).status_code == 401
    assert client.post(path + "/end", headers=logout).status_code == 204
    assert client.get("/watchlist", headers=fresh).status_code == 401
    assert client.get("/stock/AAPL", headers=fresh).status_code == 401
    quote.assert_awaited_once_with("AAPL")
    assert client.post(path, headers=logout).status_code == 401


def test_native_window_rejects_expired_launch(monkeypatch):
    from unittest.mock import Mock

    from backend.services.desktop_session import NativeWindow

    clock = Mock(return_value=100)
    monkeypatch.setattr("backend.services.desktop_session.time", Mock(monotonic=clock))
    native = NativeWindow("user")
    clock.return_value += 91
    assert native.authorize(native._proof, "user", 30) is None
