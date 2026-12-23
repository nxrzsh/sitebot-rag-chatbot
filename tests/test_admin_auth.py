import pytest

from app.ratelimit import SlidingWindow, client_ip
from tests.conftest import ADMIN_KEY, SITE_KEY

ADMIN = {"Authorization": f"Bearer {ADMIN_KEY}"}


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong"}, {"Authorization": ADMIN_KEY}, {"Authorization": f"Bearer {SITE_KEY}"}],
)
async def test_admin_routes_need_the_admin_key(client, headers):
    response = await client.get("/api/admin/anything", headers=headers)
    assert response.status_code == 401


async def test_the_admin_key_passes(client):
    assert (await client.get("/api/admin/anything", headers=ADMIN)).status_code == 404


async def test_a_stranger_is_refused_before_the_upload_is_read(client):
    consumed = []

    async def body():
        consumed.append(True)
        yield b"x" * 1024

    response = await client.post("/api/admin/documents", content=body())
    assert response.status_code == 401
    assert consumed == []


async def test_repeated_wrong_keys_are_throttled(client):
    for _ in range(10):
        await client.get("/api/admin/x", headers={"Authorization": "Bearer nope"})
    response = await client.get("/api/admin/x", headers={"Authorization": "Bearer nope"})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


def test_the_window_slides():
    now = [0.0]
    window = SlidingWindow(limit=2, seconds=60, clock=lambda: now[0])
    window.add("a")
    window.add("a")
    assert window.retry_after("a") == 60
    assert window.retry_after("b") == 0
    now[0] = 60
    assert window.retry_after("a") == 0


@pytest.mark.parametrize(
    "trusted,forwarded,expected",
    [
        (0, "1.1.1.1", "10.0.0.1"),  # no proxy configured: the header is the visitor's own words
        (1, "6.6.6.6, 2.2.2.2", "2.2.2.2"),  # only the entry our proxy added counts
        (2, "6.6.6.6, 2.2.2.2, 3.3.3.3", "2.2.2.2"),
        (2, "2.2.2.2", "10.0.0.1"),
        (1, "", "10.0.0.1"),
    ],
)
def test_client_ip(trusted, forwarded, expected):
    scope = {"client": ("10.0.0.1", 5), "headers": [(b"x-forwarded-for", forwarded.encode())] if forwarded else []}
    assert client_ip(scope, trusted) == expected
