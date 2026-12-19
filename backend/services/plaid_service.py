import asyncio
import json
import math
from typing import Any

import plaid
from cryptography.fernet import Fernet
from plaid.api import plaid_api
from plaid.exceptions import ApiException
from plaid.model.country_code import CountryCode
from plaid.model.institutions_search_request import InstitutionsSearchRequest
from plaid.model.investments_holdings_get_request import InvestmentsHoldingsGetRequest
from plaid.model.item_public_token_exchange_request import ItemPublicTokenExchangeRequest
from plaid.model.item_remove_request import ItemRemoveRequest
from plaid.model.link_token_create_request import LinkTokenCreateRequest
from plaid.model.link_token_create_request_user import LinkTokenCreateRequestUser
from plaid.model.products import Products
from plaid.model.sandbox_public_token_create_request import SandboxPublicTokenCreateRequest

from backend.config import settings
from backend.errors import AppError, ProviderError

_TIMEOUT_SECONDS = 12
_ROBINHOOD_NAMES = {
    "robinhood", "robinhood securities", "robinhood securities llc",
    "robinhood markets", "robinhood markets inc", "robinhood financial",
    "robinhood financial llc",
}


def _amount(raw: Any) -> float | None:
    """Plaid amounts are JSON numbers. Treat malformed and nonfinite values as missing."""
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    return raw if math.isfinite(raw) else None


def _setup_error(exc: Exception, fallback: str) -> ProviderError:
    """Map known Plaid setup failures without returning raw provider messages or headers."""
    if isinstance(exc, ApiException):
        try:
            body = json.loads(exc.body or "{}")
        except (ValueError, TypeError):
            body = {}
        code = body.get("error_code") if isinstance(body, dict) else None
        if code == "INVALID_API_KEYS" or exc.status == 401:
            return ProviderError(
                "plaid_auth_error",
                "Plaid rejected the credentials. Check the client ID and secret for the "
                "configured environment, then restart Aether.",
                503,
            )
        if exc.status == 403 or code in (
            "UNAUTHORIZED_ENVIRONMENT", "UNAUTHORIZED_ROUTE_ACCESS", "INVALID_PRODUCT",
            "PRODUCT_NOT_ENABLED",
        ):
            return ProviderError(
                "plaid_access_denied",
                "Check that your Plaid app has Production access to Investments in the US.",
                503,
            )
    return ProviderError("plaid_error", fallback, 502)


def _require_encryption_key() -> None:
    """Require a dedicated token encryption key before connecting real accounts."""
    try:
        Fernet(settings.plaid_encryption_key.encode())
    except ValueError:
        raise AppError(
            "invalid_encryption_key",
            "Set a valid PLAID_ENCRYPTION_KEY in .env and restart Aether. "
            "Keep the original key if you have saved connections.",
            503,
        ) from None


class PlaidService:
    def __init__(self) -> None:
        self.client = None
        if settings.plaid_client_id and settings.plaid_secret:
            environment = {
                "sandbox": plaid.Environment.Sandbox,
                "production": plaid.Environment.Production,
            }.get(settings.plaid_environment)
            if environment is None:
                return
            configuration = plaid.Configuration(
                host=environment,
                api_key={
                    "clientId": settings.plaid_client_id,
                    "secret": settings.plaid_secret,
                },
            )
            self.client = plaid_api.PlaidApi(plaid.ApiClient(configuration))

    def _require_client(self):
        """Return the Plaid client or raise a 503 error when credentials are missing."""
        if settings.plaid_environment not in ("production", "sandbox"):
            raise AppError(
                "plaid_environment_invalid",
                "Set PLAID_ENV to production or sandbox in .env and restart Aether.",
                503,
            )
        if self.client is None:
            raise AppError(
                "plaid_not_configured",
                "Set PLAID_CLIENT_ID and PLAID_SECRET in .env and restart Aether.",
                503,
            )
        return self.client

    async def check_robinhood(self) -> list[str]:
        """Find eligible US Robinhood IDs for this production app without reading an account.

        An institution match is a prerequisite. The user must still authorize access in Link.
        """
        if settings.plaid_environment != "production":
            raise AppError(
                "plaid_production_required",
                "Robinhood requires PLAID_ENV=production and production keys. "
                "Update .env and restart Aether.",
                503,
            )
        client = self._require_client()
        _require_encryption_key()
        request = InstitutionsSearchRequest(
            query="Robinhood", country_codes=[CountryCode("US")], products=[Products("investments")]
        )
        try:
            response = await asyncio.to_thread(
                client.institutions_search, request, _request_timeout=_TIMEOUT_SECONDS
            )
            ids = []
            for institution in response.to_dict()["institutions"]:
                name = institution["name"].strip().casefold().replace(",", "").rstrip(".")
                institution_id = institution["institution_id"]
                if (
                    name in _ROBINHOOD_NAMES
                    and "US" in institution["country_codes"]
                    and "investments" in institution["products"]
                    and institution_id
                    and institution_id not in ids
                ):
                    ids.append(institution_id)
        except Exception as exc:
            raise _setup_error(
                exc, "Could not check Robinhood availability with Plaid. Try again shortly."
            ) from None
        if not ids:
            raise ProviderError(
                "robinhood_unavailable",
                "Plaid did not list Robinhood for US Investments. Check your app’s access "
                "in the Plaid Dashboard or try again later.",
                503,
            )
        return ids

    async def create_link_token(self, user_id: str) -> str:
        """Request a Plaid Link token for this user's US investment accounts."""
        client = self._require_client()
        if settings.plaid_environment == "production":
            _require_encryption_key()
        request = LinkTokenCreateRequest(
            products=[Products("investments")],
            client_name="Aether",
            country_codes=[CountryCode("US")],
            language="en",
            user=LinkTokenCreateRequestUser(client_user_id=user_id),
        )
        try:
            response = await asyncio.to_thread(
                client.link_token_create, request, _request_timeout=_TIMEOUT_SECONDS
            )
            return response.link_token
        except Exception as exc:
            raise _setup_error(exc, "Plaid could not start Link. Please try again.") from None

    async def remove_item(self, access_token: str) -> None:
        """Revoke one Plaid Item. Keep its encrypted token locally if removal fails."""
        client = self._require_client()
        request = ItemRemoveRequest(access_token=access_token)
        try:
            await asyncio.to_thread(client.item_remove, request, _request_timeout=_TIMEOUT_SECONDS)
        except Exception:
            raise ProviderError(
                "plaid_remove_failed",
                "Plaid could not confirm disconnection. Check your Plaid connections and retry.",
                502,
            ) from None

    async def create_sandbox_public_token(self) -> str:
        """Request a test public token or raise a 403 error outside Plaid's sandbox."""
        if settings.plaid_environment != "sandbox":
            raise AppError(
                "sandbox_only",
                "Sandbox public tokens are unavailable outside sandbox mode",
                403,
            )
        client = self._require_client()
        request = SandboxPublicTokenCreateRequest(
            institution_id="ins_109508",
            initial_products=[Products("investments")],
        )
        try:
            response = await asyncio.to_thread(
                client.sandbox_public_token_create, request, _request_timeout=_TIMEOUT_SECONDS
            )
            return response.public_token
        except Exception:
            raise ProviderError("plaid_error", "Plaid sandbox token creation failed", 502) from None

    async def exchange_public_token(self, public_token: str) -> dict[str, str]:
        """Exchange a public token for an item ID and a server-only access token.

        The caller must encrypt the access token before storing it.
        """
        client = self._require_client()
        if settings.plaid_environment == "production":
            _require_encryption_key()
        request = ItemPublicTokenExchangeRequest(public_token=public_token)
        try:
            response = await asyncio.to_thread(
                client.item_public_token_exchange, request, _request_timeout=_TIMEOUT_SECONDS
            )
            return {
                "access_token": response.access_token,
                "item_id": response.item_id,
            }
        except Exception:
            raise ProviderError("plaid_error", "Plaid public-token exchange failed", 502) from None

    async def get_holdings(self, access_token: str) -> dict[str, Any]:
        """Fetch raw holdings with an access token. A failed Plaid call raises ProviderError."""
        client = self._require_client()
        request = InvestmentsHoldingsGetRequest(access_token=access_token)
        try:
            response = await asyncio.to_thread(
                client.investments_holdings_get, request, _request_timeout=20
            )
            return response.to_dict()
        except Exception:
            raise ProviderError(
                "plaid_holdings_error",
                "Plaid investment holdings are unavailable",
                502,
            ) from None

    @staticmethod
    def clean_holdings(data: dict[str, Any]) -> list[dict[str, Any]]:
        """Join Plaid holdings to securities by ID and keep one row per holding.

        Unmatched securities have no ticker or name and use type "other".
        Missing values stay unknown. Explicit non-USD amounts are withheld
        because the portfolio has no currency conversion. Quantities remain intact.
        """
        securities = {security["security_id"]: security for security in data.get("securities", [])}
        portfolio = []
        for holding in data.get("holdings", []):
            security = securities.get(holding.get("security_id"), {})
            currency = holding.get("iso_currency_code") or holding.get("unofficial_currency_code")
            usd = currency is None or currency == "USD"
            portfolio.append(
                {
                    "ticker": security.get("ticker_symbol"),
                    "name": security.get("name"),
                    "type": str(security.get("type") or "other").lower(),
                    "shares": _amount(holding.get("quantity")),
                    "price": _amount(holding.get("institution_price")) if usd else None,
                    "value": _amount(holding.get("institution_value")) if usd else None,
                    "account_id": holding.get("account_id"),
                }
            )
        return portfolio


plaid_service = PlaidService()
