import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from cryptography.fernet import Fernet
from plaid.exceptions import ApiException

from backend.errors import AppError, ProviderError
from backend.services.plaid_service import PlaidService


class FakeResponse:
    def to_dict(self):
        return {"accounts": [], "holdings": [], "securities": []}


class FakePlaidClient:
    def investments_holdings_get(self, _request, *, _request_timeout):
        assert 0 < _request_timeout < 25
        return FakeResponse()


def test_clean_holdings_joins_security_metadata():
    data = {
        "securities": [
            {
                "security_id": "security-1",
                "ticker_symbol": "AAPL",
                "name": "Apple",
                "type": "equity",
            }
        ],
        "holdings": [
            {
                "security_id": "security-1",
                "account_id": "account-1",
                "quantity": 2,
                "institution_price": 200,
                "institution_value": 400,
            }
        ],
    }

    result = PlaidService.clean_holdings(data)

    assert result == [
        {
            "ticker": "AAPL",
            "name": "Apple",
            "type": "equity",
            "shares": 2,
            "price": 200,
            "value": 400,
            "account_id": "account-1",
        }
    ]


def test_get_holdings_uses_mocked_plaid_client():
    service = PlaidService()
    service.client = FakePlaidClient()

    result = asyncio.run(service.get_holdings("fake-token"))

    assert result == {"accounts": [], "holdings": [], "securities": []}


def test_holdings_preserve_unknown_values_and_exclude_foreign_amounts():
    holding = {"quantity": 1.25, "institution_price": 5, "institution_value": 6.25}
    rows = PlaidService.clean_holdings({"holdings": [
        {"institution_price": 1},
        {**holding, "iso_currency_code": "USD", "institution_value": 0},
        {**holding, "iso_currency_code": "CAD"},
        {**holding, "unofficial_currency_code": "BTC"},
    ]})
    assert [(row["price"], row["value"]) for row in rows] == [
        (1, None), (5, 0), (None, None), (None, None)
    ]
    assert rows[2]["shares"] == rows[3]["shares"] == 1.25


@pytest.fixture
def production(monkeypatch):
    """Replace settings and the synchronous SDK transport with synthetic test values."""
    config = SimpleNamespace(
        plaid_environment="production", plaid_client_id="test-client", plaid_secret="test-secret",
        plaid_encryption_key=Fernet.generate_key().decode(),
    )
    monkeypatch.setattr("backend.services.plaid_service.settings", config)
    client = Mock()
    monkeypatch.setattr("backend.services.plaid_service.plaid_api.PlaidApi", lambda _: client)
    return config, client


@pytest.mark.parametrize(("field", "value", "code"), [
    ("plaid_environment", "sandbox", "plaid_production_required"),
    ("plaid_environment", "staging", "plaid_production_required"),
    ("plaid_secret", "", "plaid_not_configured"),
    ("plaid_client_id", "", "plaid_not_configured"),
    ("plaid_encryption_key", "", "invalid_encryption_key"),
    ("plaid_encryption_key", "bad", "invalid_encryption_key"),
])
def test_robinhood_checks_production_config_before_search(production, field, value, code):
    config, client = production
    setattr(config, field, value)
    with pytest.raises(AppError) as error:
        asyncio.run(PlaidService().check_robinhood())
    assert error.value.code == code
    assert not client.mock_calls


def test_robinhood_search_accepts_only_exact_us_investment_matches(production):
    _, client = production
    default = {
        "name": "Robinhood", "institution_id": "ins_1",
        "country_codes": ["US"], "products": ["investments"],
    }
    client.institutions_search.return_value.to_dict.return_value = {"institutions": [
        default, default,
        {**default, "name": "Robinhood Securities", "institution_id": "ins_2"},
        {**default, "name": "ROBINHOOD Markets, Inc.", "institution_id": "ins_3"},
        {**default, "name": "Robinhood Credit Union", "institution_id": "ins_4"},
        {**default, "products": ["auth"], "institution_id": "ins_5"},
        {**default, "country_codes": ["CA"], "institution_id": "ins_6"},
    ]}
    assert asyncio.run(PlaidService().check_robinhood()) == ["ins_1", "ins_2", "ins_3"]
    call = client.institutions_search.call_args
    assert call.args[0].to_dict() == {
        "query": "Robinhood", "country_codes": ["US"], "products": ["investments"]
    }
    assert 0 < call.kwargs["_request_timeout"] < 25
    client.link_token_create.assert_not_called()


def test_robinhood_unavailable_is_explicit(production):
    _, client = production
    client.institutions_search.return_value.to_dict.return_value = {"institutions": []}
    with pytest.raises(ProviderError) as error:
        asyncio.run(PlaidService().check_robinhood())
    assert error.value.code == "robinhood_unavailable"


@pytest.mark.parametrize(("status", "body", "code"), [
    (400, '{"error_code":"INVALID_API_KEYS"}', "plaid_auth_error"),
    (400, '{"error_code":"UNAUTHORIZED_ROUTE_ACCESS"}', "plaid_access_denied"),
    (403, "private body", "plaid_access_denied"),
    (401, "private body", "plaid_auth_error"),
    (502, "private body", "plaid_error"),
])
def test_robinhood_setup_errors_are_safe(production, status, body, code):
    _, client = production
    failure = ApiException(status=status, reason="private reason")
    failure.body = body
    client.institutions_search.side_effect = failure
    with pytest.raises(ProviderError) as error:
        asyncio.run(PlaidService().check_robinhood())
    assert error.value.code == code
    assert error.value.status_code in (502, 503)
    assert error.value.__suppress_context__
    assert "private" not in error.value.message


def test_aether_link_requests_only_investments_and_removal_revokes_item(production):
    _, client = production
    service = PlaidService()
    client.link_token_create.return_value.link_token = "test-link"
    assert asyncio.run(service.create_link_token("owner")) == "test-link"
    assert client.link_token_create.call_args.args[0].to_dict() == {
        "client_name": "Aether", "products": ["investments"], "country_codes": ["US"],
        "language": "en", "user": {"client_user_id": "owner"},
    }
    assert asyncio.run(service.remove_item("test-token")) is None
    call = client.item_remove.call_args
    assert call.args[0].to_dict() == {"access_token": "test-token"}
    assert 0 < call.kwargs["_request_timeout"] < 25
    client.item_remove.side_effect = TimeoutError("test-token")
    with pytest.raises(ProviderError) as error:
        asyncio.run(service.remove_item("test-token"))
    assert error.value.code == "plaid_remove_failed"
    assert "test-token" not in error.value.message
