import json
from datetime import date, timedelta
from decimal import Decimal
from zipfile import ZipFile

import httpx
import pandas as pd
import pytest
from openpyxl import load_workbook
from typer.testing import CliRunner

from bot.__main__ import app
from bot.data import database, points
from bot.report import export
from bot.summary import Delivery, deliver, send, summary

end = date(2026, 2, 2)
start = date(2026, 1, 1)


@pytest.fixture
def sample():
    return pd.DataFrame(
        [
            (k, d, Decimal(v))
            for k, a, b in [
                (1, "5", "5.25"),
                (432, "15", "14.75"),
                (433, "0.45", "0.70"),
            ]
            for d, v in [(start, a), (end - timedelta(days=1), b)]
        ],
        columns=["series", "day", "value"],
    )


@pytest.fixture
def settings(tmp_path):
    return Delivery(
        _env_file=None,
        output=tmp_path,
        telegram_chat_id="123",
        telegram_bot_token="mock-key",
        ipca_limit="0.6",
        usd_limit="5",
        selic_limit="15",
    )


def test_comparison(sample, settings):
    text = summary(sample, settings, end)
    assert "+5,00%" in text and "-0,25 p.p." in text and "+0,25 p.p." in text
    assert "02/2026" in text and text.count("Alerta:") == 2
    settings.usd_limit = Decimal("5.25")
    assert summary(sample, settings, end).count("Alerta:") == 1


def test_sparse(sample, settings):
    text = summary(sample.head(1), settings, end)
    assert "Sem base anterior" in text and text.count("Sem observação") == 2
    with pytest.raises(ValueError):
        summary(sample.head(0), settings, end)


def test_notifications(sample, settings):
    messages = []

    def receive(r):
        assert r.method == "POST" and r.url.host == "api.telegram.org"
        body = json.loads(r.content)
        assert body["chat_id"] == "123"
        messages.append(body["text"])
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    with httpx.Client(transport=httpx.MockTransport(receive)) as c:
        assert deliver(c, settings, sample, end)
        assert not deliver(c, settings, sample, end)
        assert deliver(c, settings, sample, end + timedelta(days=1))
    assert (
        len(messages) == 2 and "Alerta:" in messages[0] and "Alerta:" not in messages[1]
    )


@pytest.mark.parametrize("status", [200, 403, 429, 503, None])
def test_failed_post_not_replayed(status, settings, sample):
    requests = []

    def fail(r):
        requests.append(1)
        if status is None:
            raise httpx.ReadTimeout("mock-key")
        return httpx.Response(status, json={"ok": False})

    with (
        httpx.Client(transport=httpx.MockTransport(fail)) as c,
        pytest.raises(RuntimeError) as err,
    ):
        deliver(c, settings, sample, end)
    assert "mock-key" not in str(err.value) and len(requests) == 1
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200, json={"ok": True, "result": {"message_id": 4}}
            )
        )
    ) as c:
        assert deliver(c, settings, sample, end)


def test_no_credentials(settings):
    settings.telegram_bot_token = None
    with pytest.raises(ValueError):
        send(None, settings, "mock")


def test_files(sample, settings):
    export(sample, settings, start, end)
    path = settings.output / "indicadores.xlsx"
    book = load_workbook(path)
    assert book.sheetnames == ["Resumo", "Dólar", "Selic", "IPCA"]
    assert book["Resumo"]["D7"].value == "Cruzado"
    assert book["Dólar"]["B3"].value == 5.25
    assert book["Selic"]["A2"].value.date() == start
    assert book["IPCA"].freeze_panes == "A2"
    for i, sheet in enumerate(book.worksheets[1:], 5):
        link = book["Resumo"].cell(i, 1).hyperlink
        assert link.location == f"'{sheet.title}'!A1" and link.target is None
        assert sheet["D1"].hyperlink.location == "Resumo!A1"
        assert sheet["D1"].hyperlink.target is None
    with ZipFile(path) as z:
        assert z.testzip() is None
        assert len([f for f in z.namelist() if f.startswith("xl/charts/chart")]) == 3
    assert (
        (settings.output / "indicadores.png")
        .read_bytes()
        .startswith(bytes.fromhex("89504e47"))
    )
    with pytest.raises(ValueError):
        export(sample.head(0), settings, start, end)


def test_cli_preview_is_offline(tmp_path, sample, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OUTPUT", str(tmp_path))
    engine = database(tmp_path)
    with engine.begin() as c:
        c.execute(points.insert(), sample.to_dict("records"))
    cmd = CliRunner()
    args = ["--inicio", start.isoformat(), "--fim", end.isoformat()]
    preview = cmd.invoke(app, ["enviar", *args])
    assert preview.exit_code == 0 and "Dólar" in preview.stdout
    assert cmd.invoke(app, ["relatorio", *args]).exit_code == 0
    assert (tmp_path / "indicadores.xlsx").exists()
    engine.dispose()
