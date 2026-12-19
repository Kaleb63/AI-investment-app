from pydantic import BaseModel, Field


class PublicTokenRequest(BaseModel):
    public_token: str = Field(min_length=1, max_length=2048, repr=False)
    institution_id: str | None = Field(default=None, max_length=255)
    institution_name: str | None = Field(default=None, max_length=255)


class PlaidConnectionResponse(BaseModel):
    id: str
    item_id: str
    institution_id: str | None
    institution_name: str | None
    connection_status: str
