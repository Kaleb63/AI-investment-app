from fastapi import APIRouter

router = APIRouter(tags=["health"])


# Confirm the API is running without requiring credentials.
@router.get("/", summary="Confirm that the API is running")
async def home():
    return {"message": "Investment app backend is running"}


# Report that the API can respond. This check skips the database and external providers.
@router.get("/health", summary="Deployment health check")
async def health():
    return {"status": "healthy"}
