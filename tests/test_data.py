from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest

from bot.data import TemporaryError, collect, database, fetch, read, windows

day = date(2025, 1, 1)


def test_daily_rejects_partial_batch(tmp_path):
    db = database(tmp_path)

    def respond(request):
        return httpx.Response(
            200,
            json=[]
            if ".433/" in request.url.path
            else [dict(data="01/01/2025", valor="5")],
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as c:
        with pytest.raises(ValueError, match="incompleta"):
            collect(db, c, day, day, require_all=True)
        assert read(db, day, day).empty
        assert collect(db, c, day, day) == 2


def test_monthly_boundary():
    payload = [
        {"data": "01/01/2025", "valor": "0.33"},
        {"data": "01/02/2025", "valor": "0.7"},
    ]
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload))
    ) as c:
        assert [
            p.data for p in fetch(c, 433, date(2025, 1, 15), date(2025, 2, 10))
        ] == [date(2025, 2, 1)]
        with pytest.raises(ValueError):
            fetch(c, 1, date(2025, 1, 15), date(2025, 2, 10))


def test_ranges():
    ranges = list(windows(date(2000, 2, 29), day))
    assert len(ranges) == 3 and ranges[-1][-1] == day
    assert all((b - a).days < 3650 for a, b in ranges)
    assert all(b + timedelta(days=1) == c for (_, b), (c, _) in zip(ranges, ranges[1:]))
    with pytest.raises(ValueError):
        list(windows(date(2026, 1, 1), day))


@pytest.mark.parametrize("status", [204, 404, 200])
def test_no_quote(status):
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                status, json=[] if status == 200 else {"erro": "Valor não encontrado"}
            )
        )
    ) as client:
        assert fetch(client, 1, day, day) == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        [{"data": "02/01/2025", "valor": "2"}],
        [{"data": "01/01/2025", "valor": "NaN"}],
    ],
)
def test_invalid(payload):
    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload))
        ) as c,
        pytest.raises(ValueError),
    ):
        fetch(c, 1, day, day)


def test_idempotent_revision(tmp_path):
    db = database(tmp_path)
    value = "5.4321"

    def respond(request):
        assert request.url.params["dataInicial"] == "01/01/2025"
        assert request.url.params["dataFinal"] == "01/01/2025"
        return httpx.Response(200, json=[dict(data="01/01/2025", valor=value)] * 2)

    with httpx.Client(transport=httpx.MockTransport(respond)) as c:
        assert collect(db, c, day, day) == 3
        collect(db, c, day, day)
        value = "5.50"
        collect(db, c, day, day)
    assert list(read(db, day, day).value) == [Decimal("5.5")] * 3


def test_atomic_failure(tmp_path, monkeypatch):
    db = database(tmp_path)
    attempts = []

    def respond(request):
        if ".432/" in request.url.path:
            attempts.append(1)
            return httpx.Response(503)
        return httpx.Response(200, json=[dict(data="01/01/2025", valor="1")])

    monkeypatch.setattr("time.sleep", lambda _: None)
    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as c,
        pytest.raises(TemporaryError),
    ):
        collect(db, c, day, day)
    assert len(attempts) == 3 and read(db, day, day).empty


def test_retry_timeout(monkeypatch):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)

    def respond(request):
        if not waits:
            raise httpx.ReadTimeout("busy")
        return httpx.Response(200, json=[])

    with httpx.Client(transport=httpx.MockTransport(respond)) as c:
        assert fetch(c, 1, day, day) == []
    assert waits == [1]
