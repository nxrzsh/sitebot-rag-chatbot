"""The admin's list of questions the files could not answer. Nothing here says who asked."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import UnansweredQuestion

router = APIRouter(prefix="/api/admin/unanswered", tags=["unanswered"])


class UnansweredItem(BaseModel):
    id: int
    asked_on: date
    question: str
    times_asked: int


class UnansweredPage(BaseModel):
    total: int
    items: list[UnansweredItem]


@router.get("", response_model=UnansweredPage)
async def list_unanswered(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> UnansweredPage:
    total = (await session.execute(select(func.count()).select_from(UnansweredQuestion))).scalar_one()
    rows = (
        await session.execute(
            select(UnansweredQuestion)
            # Not by id: the order rows were added must not show through.
            .order_by(UnansweredQuestion.times_asked.desc(), UnansweredQuestion.asked_on.desc(), UnansweredQuestion.question)
            .limit(limit)
            .offset(offset)
        )
    ).scalars()
    return UnansweredPage(total=total, items=[UnansweredItem.model_validate(q, from_attributes=True) for q in rows])


@router.delete("/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
async def dismiss_unanswered(question_id: int, session: AsyncSession = Depends(get_session)) -> Response:
    result = await session.execute(delete(UnansweredQuestion).where(UnansweredQuestion.id == question_id))
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such question")
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
