from sqlalchemy import func, select

from tests.conftest import ADMIN_KEY

ADMIN = {"Authorization": f"Bearer {ADMIN_KEY}"}
URL = "/api/admin/documents"


async def upload(client, *files):
    return await client.post(URL, headers=ADMIN, files=[("files", (name, data)) for name, data in files])


async def listed(client):
    return (await client.get(URL, headers=ADMIN)).json()["items"]


async def chunk_total(session):
    from app.models import Chunk

    return (await session.execute(select(func.count()).select_from(Chunk))).scalar_one()


async def test_several_files_upload_at_once_and_each_reports_its_own_result(client):
    response = await upload(
        client,
        ("Opening hours.txt", b"We open at nine and close at five."),
        ("photo.png", b"not a document"),
        ("prices.md", b"# Prices\n\nA tune up costs 40 dollars."),
    )
    assert response.status_code == 202
    results = response.json()["results"]
    assert [r["file_name"] for r in results] == ["Opening hours.txt", "photo.png", "prices.md"]
    assert results[0]["id"] and results[0]["error"] is None
    assert results[1]["id"] is None and "Upload a PDF" in results[1]["error"]
    documents = await listed(client)
    assert {(d["title"], d["status"]) for d in documents} == {("Opening hours", "ready"), ("prices", "ready")}
    assert all(d["chunk_count"] == 1 for d in documents)


async def test_uploading_the_same_name_again_replaces_the_document(client, session):
    first = (await upload(client, ("hours.txt", b"We open at nine every day."))).json()["results"][0]["id"]
    second = (await upload(client, ("HOURS.txt", b"We open at ten every day."))).json()["results"][0]["id"]
    assert [d["id"] for d in await listed(client)] == [second]
    assert (await client.get(f"{URL}/{first}", headers=ADMIN)).status_code == 404
    assert await chunk_total(session) == 1


async def test_a_replacement_that_cannot_be_read_replaces_nothing(client):
    good = (await upload(client, ("hours.txt", b"We open at nine every day."))).json()["results"][0]["id"]
    await upload(client, ("hours.txt", b"   \n  "))
    by_status = {d["status"]: d for d in await listed(client)}
    assert by_status["ready"]["id"] == good
    assert by_status["failed"]["error"] == "The file contains no text."


async def test_delete_removes_the_document_and_its_passages(client, session):
    document_id = (await upload(client, ("hours.txt", b"We open at nine every day."))).json()["results"][0]["id"]
    assert (await client.delete(f"{URL}/{document_id}", headers=ADMIN)).status_code == 204
    assert await listed(client) == []
    assert await chunk_total(session) == 0
    assert (await client.delete(f"{URL}/{document_id}", headers=ADMIN)).status_code == 404


async def test_too_large_a_file_and_too_many_files_are_refused(client):
    big = (await upload(client, ("big.txt", b"a " * (6 * 1024 * 1024)))).json()["results"][0]
    assert big["id"] is None and "larger than 10 MB" in big["error"]
    many = await upload(client, *[(f"{n}.txt", b"some text here") for n in range(51)])
    assert many.status_code == 422


async def test_an_unfinished_document_is_read_after_a_restart(session):
    from app.models import Document
    from app.rag.ingest import ingest_unfinished

    document = Document(title="t", file_name="t.txt", file_format="txt", file_size=10, content=b"Some useful text here.")
    session.add(document)
    await session.commit()
    assert await ingest_unfinished() == 1
    await session.refresh(document)
    assert (document.status, document.chunk_count) == ("ready", 1)
