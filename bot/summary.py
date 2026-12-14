from decimal import ROUND_HALF_UP, Decimal

import httpx
from pydantic import SecretStr

from bot.data import SERIES, Settings


class Delivery(Settings):
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: SecretStr | None = None


def number(value, digits=2, signed=False):
    if value is None:
        return "—"
    rounded = value.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    if rounded == 0:
        rounded = abs(rounded)
    return format(rounded, ("+" if signed else "") + f".{digits}f").replace(".", ",")


def describe(df, code, settings):
    series = df.loc[df.series == code].sort_values("day")
    title, unit, key = SERIES[code]
    if series.empty:
        return title, "Sem observação", "", False
    last = series.iloc[-1]
    stamp = last.day.strftime("%m/%Y" if code == 433 else "%d/%m/%Y")
    value = ("R$ " + number(last.value, 4)) if code == 1 else number(last.value) + unit
    delta = "Sem base anterior"
    alert = False
    if len(series) > 1:
        before = series.iloc[-2].value
        change = last.value - before
        if code == 1:
            if before:
                delta = number(100 * change / before, signed=True) + "%"
        else:
            delta = number(change, signed=True) + " p.p."
        limit = getattr(settings, key)
        alert = limit is not None and before <= limit < last.value
    return title, value + " · " + stamp, delta, alert


def summary(df, settings, end, seen=()):
    if df.empty:
        raise ValueError("Sem dados no período")
    lines = [f"Indicadores até {end:%d/%m/%Y}", ""]
    for code in SERIES:
        title, latest, delta, alert = describe(df, code, settings)
        lines.append(f"{title} · {latest}")
        if delta:
            lines.append(f"Variação: {delta}")
        if alert and code not in seen:
            threshold = getattr(settings, SERIES[code][2])
            lines.append(
                "Alerta: superou "
                + number(threshold, 4 if code == 1 else 2)
                + " "
                + SERIES[code][1]
            )
        lines.append("")
    lines.append(
        "Comparação com a observação anterior disponível. IPCA mensal. Fonte: BCB/SGS e IBGE."
    )
    return "\n".join(lines)


def send(client, settings, text):
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        raise ValueError("Configure TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID.")
    token = settings.telegram_bot_token.get_secret_value()
    chat = settings.telegram_chat_id.get_secret_value()
    # A timeout can happen after delivery. Do not replay an ambiguous POST.
    try:
        response = client.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text},
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
        if data.get("ok") is True and data.get("result", {}).get("message_id"):
            return
    except (httpx.HTTPError, ValueError, AttributeError):
        pass
    raise RuntimeError(
        "Entrega não confirmada. Confira o chat antes de tentar novamente."
    )


def deliver(client, settings, df, end):
    import hmac
    import sqlite3
    from contextlib import closing

    if not settings.telegram_chat_id or not settings.telegram_bot_token:
        raise ValueError("Configure TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID.")
    destination = hmac.digest(
        settings.telegram_bot_token.get_secret_value().encode(),
        settings.telegram_chat_id.get_secret_value().encode(),
        "sha256",
    ).hex()
    with (
        closing(sqlite3.connect(settings.output / "sgs.sqlite", timeout=20)) as conn,
        conn,
    ):
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS receipts (destination TEXT, event TEXT, PRIMARY KEY(destination,event))"
        )
        daily = f"summary:{end}"

        def recorded(event):
            return conn.execute(
                "SELECT 1 FROM receipts WHERE destination=? AND event=?",
                (destination, event),
            ).fetchone()

        if recorded(daily):
            return False
        events = {}
        for code in SERIES:
            if describe(df, code, settings)[3]:
                stamp = df.loc[df.series == code].day.max()
                events[code] = f"alert:{code}:{stamp}"
        seen = {code for code, event in events.items() if recorded(event)}
        send(client, settings, summary(df, settings, end, seen))
        conn.executemany(
            "INSERT OR IGNORE INTO receipts VALUES (?,?)",
            [(destination, event) for event in [daily, *events.values()]],
        )
    return True
