"""Keep each profile's production and sandbox connections separate."""

from backend.config import settings
from backend.models import PlaidItem, User
from backend.services.security_service import decrypt_secret


def current_connections(user: User) -> list[PlaidItem]:
    """Filter by the environment in Plaid's access token, before any provider request.

    Existing databases have no environment column. Keep older opaque tokens usable
    but never send a known production token to the sandbox or vice versa.
    """
    other = "sandbox" if settings.plaid_environment == "production" else "production"
    return [
        item for item in user.plaid_items
        if not decrypt_secret(item.encrypted_access_token).startswith(f"access-{other}-")
    ]


def is_robinhood(item: PlaidItem) -> bool:
    """Match saved institution labels for desktop navigation and duplicate warnings."""
    return "robinhood" in (item.institution_name or "").casefold()
