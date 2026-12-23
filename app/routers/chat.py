"""The public chat: one question in, one answer out. Nothing about the visitor is stored.

Visitors are anonymous. Earlier questions, if the website wants follow-ups to work, are sent by the
client each time; earlier answers are never accepted, so nobody can forge what the bot "said".
"""
import hmac
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.llm.base import LLMProvider, ProviderError
from app.prompt import build_system_prompt
from app.rag.answer import Source, check_reply
from app.rag.retrieve import find_passages
from app.rag.unanswered import record_unanswered
from app.ratelimit import client_ip
from app.routers.ai_settings import get_active_provider

log = logging.getLogger("sitebot.chat")

MAX_QUESTION_CHARS = 1000
MAX_PREVIOUS_QUESTIONS = 3
FAILURE_TEXT = "The assistant could not answer right now. Please try again in a little while."


async def check_visitor(
    request: Request,
    x_site_key: str = Header(""),
    origin: str = Header(""),
    x_session_id: str | None = Header(None, max_length=100),
) -> None:
    ip = client_ip(request.scope, settings.TRUSTED_PROXY_COUNT)
    wait = request.app.state.limits.admit(ip, x_session_id)
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many questions. Please wait a moment.",
            headers={"Retry-After": str(wait)},
        )
    if not hmac.compare_digest(x_site_key.encode(), settings.SITE_KEY.encode()) or origin not in settings.origins:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="This website is not allowed to use the chat.")


router = APIRouter(prefix="/api/chat", tags=["chat"], dependencies=[Depends(check_visitor)])

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS)]


class ChatIn(BaseModel):
    question: Question
    previous_questions: list[Question] = Field(default_factory=list, max_length=MAX_PREVIOUS_QUESTIONS)

    @field_validator("question", "previous_questions", mode="before")
    @classmethod
    def _no_nul(cls, value):
        # Postgres cannot store a NUL character.
        if isinstance(value, list):
            return [v.replace("\x00", "") if isinstance(v, str) else v for v in value]
        return value.replace("\x00", "") if isinstance(value, str) else value


class ChatOut(BaseModel):
    answer: str
    answered: bool
    sources: list[Source] = []


def _not_answered(text: str | None = None) -> ChatOut:
    return ChatOut(answer=text or settings.NO_ANSWER_REPLY, answered=False)


async def _record(session: AsyncSession, question: str) -> ChatOut:
    await record_unanswered(session, question)
    await session.commit()
    return _not_answered()


def _user_message(body: ChatIn) -> str:
    if not body.previous_questions:
        return body.question
    earlier = "\n".join(f"- {' '.join(q.split())}" for q in body.previous_questions)
    return f"My earlier questions, for context only:\n{earlier}\n\nMy question now: {body.question}"


@router.post("", response_model=ChatOut)
async def ask(
    body: ChatIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    provider: LLMProvider | None = Depends(get_active_provider),
) -> ChatOut:
    if provider is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="The assistant has not been set up yet.")
    try:
        passages = await find_passages(
            session,
            question=body.question,
            previous_question=body.previous_questions[-1] if body.previous_questions else None,
        )
    except Exception:
        # Not recorded as unanswered: the files may well cover it.
        log.warning("Document search failed", exc_info=True)
        return _not_answered(FAILURE_TEXT)
    if not passages:
        return await _record(session, body.question)  # nothing to answer from: the model is not asked

    if not request.app.state.limits.budget.spend():
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="The assistant has reached its limit for today.")
    await session.commit()  # give the database connection back before the slow call
    try:
        reply = await provider.complete(
            build_system_prompt(settings.SITE_NAME, passages), [{"role": "user", "content": _user_message(body)}]
        )
    except ProviderError as exc:
        log.warning("Model provider failed: %s", exc)  # messages never carry the key or the response body
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=FAILURE_TEXT) from None

    checked = check_reply(reply.replace("\x00", ""), passages)
    if checked is None:
        return await _record(session, body.question)
    return ChatOut(answer=checked[0], answered=True, sources=checked[1])
