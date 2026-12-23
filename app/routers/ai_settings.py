"""The model provider the site uses: chosen by the admin, key encrypted at rest and never returned."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from app.crypto import decrypt, encrypt
from app.db import get_session
from app.llm.base import LLMProvider, ProviderError
from app.llm.registry import build_provider
from app.models import AISettings

router = APIRouter(prefix="/api/admin/ai-provider", tags=["model provider"])

Trimmed = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class AIView(BaseModel):
    provider: str | None = None
    model: str | None = None
    key_set: bool = False


class AIUpdate(BaseModel):
    provider: Literal["openai", "gemini", "anthropic", "deepseek", "groq"]
    model: Trimmed
    api_key: Trimmed | None = None  # omitted: keep the stored key (same provider only)


async def get_active_provider(session: AsyncSession = Depends(get_session)) -> LLMProvider | None:
    row = await session.get(AISettings, 1)
    if row is None:
        return None
    return build_provider(row.provider, decrypt(row.api_key_encrypted), row.model)


def _view(row: AISettings | None) -> AIView:
    return AIView() if row is None else AIView(provider=row.provider, model=row.model, key_set=True)


@router.get("", response_model=AIView)
async def read_settings(session: AsyncSession = Depends(get_session)) -> AIView:
    return _view(await session.get(AISettings, 1))


@router.put("", response_model=AIView)
async def save_settings(body: AIUpdate, session: AsyncSession = Depends(get_session)) -> AIView:
    row = await session.get(AISettings, 1)
    # A stored key belongs to one provider; sending it to another would leak it.
    if body.api_key is None and (row is None or row.provider != body.provider):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="api_key is required for this provider")
    encrypted = encrypt(body.api_key) if body.api_key is not None else row.api_key_encrypted
    if row is None:
        row = AISettings(id=1)
        session.add(row)
    row.provider, row.model, row.api_key_encrypted = body.provider, body.model, encrypted
    await session.commit()
    return _view(row)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def forget_settings(session: AsyncSession = Depends(get_session)) -> Response:
    row = await session.get(AISettings, 1)
    if row is not None:
        await session.delete(row)
        await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/test")
async def test_connection(provider: LLMProvider | None = Depends(get_active_provider)) -> dict:
    if provider is None:
        return {"ok": False, "error": "No model provider is configured yet."}
    try:
        await provider.complete("Reply with the single word OK.", [{"role": "user", "content": "ping"}], max_tokens=200)
    except ProviderError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True}
