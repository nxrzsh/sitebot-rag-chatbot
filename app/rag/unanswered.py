"""Records a question the files could not answer. It is given the question and nothing else."""
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Visitors are anonymous, so someone could fill the list with their own words. At most this many
# different questions are kept per day; further new ones are dropped, known ones are still counted.
MAX_DISTINCT_PER_DAY = 100

_KEY = "md5(lower(btrim(regexp_replace({}, '\\s+', ' ', 'g'))))"
_UPSERT = text(
    "INSERT INTO unanswered_questions (asked_on, question) VALUES (:day, :question) "
    f"ON CONFLICT (asked_on, ({_KEY.format('question')})) "
    "DO UPDATE SET times_asked = unanswered_questions.times_asked + 1"
)
_COUNT = text("SELECT count(*) FROM unanswered_questions WHERE asked_on = :day")
_COUNT_ONLY = text(
    "UPDATE unanswered_questions SET times_asked = times_asked + 1 "
    f"WHERE asked_on = :day AND {_KEY.format('question')} = {_KEY.format(':question')}"
)


async def record_unanswered(session: AsyncSession, question: str) -> None:
    """Adds the question (or counts it again). The caller commits."""
    params = {"day": datetime.now(timezone.utc).date(), "question": question.strip()}
    kept = (await session.execute(_COUNT, params)).scalar_one()
    await session.execute(_UPSERT if kept < MAX_DISTINCT_PER_DAY else _COUNT_ONLY, params)
