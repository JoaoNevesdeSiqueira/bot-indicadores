from datetime import date, timedelta
from typing import Annotated

import httpx
import typer

from bot.data import collect, database, log, read, today
from bot.summary import Delivery, deliver, summary

app = typer.Typer(
    no_args_is_help=True, pretty_exceptions_enable=False, add_completion=False
)
Start = Annotated[
    str | None,
    typer.Option("--inicio", help="AAAA-MM-DD, padrão de 365 dias inclusivos"),
]
End = Annotated[
    str | None, typer.Option("--fim", help="AAAA-MM-DD, padrão de hoje em São Paulo")
]


def period(inicio, fim):
    end = date.fromisoformat(fim) if fim else today()
    start = date.fromisoformat(inicio) if inicio else end - timedelta(days=364)
    return start, end


@app.command()
def coletar(inicio: Start = None, fim: End = None, exigir_todas: bool = False):
    """Atualiza as três séries no SQLite."""
    settings = Delivery()
    start, end = period(inicio, fim)
    with httpx.Client() as client:
        count = collect(
            database(settings.output), client, start, end, require_all=exigir_todas
        )
    log("collected", count=count, start=start, end=end)


@app.command()
def relatorio(inicio: Start = None, fim: End = None):
    """Gera Excel e PNG a partir dos dados locais."""
    from bot.report import export

    settings = Delivery()
    start, end = period(inicio, fim)
    df = read(database(settings.output), start, end)
    export(df, settings, start, end)
    log("exported", folder=settings.output, rows=len(df))


@app.command()
def enviar(inicio: Start = None, fim: End = None, confirmar: bool = False):
    """Mostra o texto localmente. Use --confirmar para enviar ao Telegram."""
    settings = Delivery()
    start, end = period(inicio, fim)
    df = read(database(settings.output), start, end)
    text = summary(df, settings, end)
    if not confirmar:
        typer.echo(text)
        return
    if set(df.series) != {1, 432, 433}:
        raise ValueError("Envio requer todas as séries")

    with httpx.Client() as client:
        delivered = deliver(client, settings, df, end)
    log("telegram_delivered" if delivered else "already_sent", end=end)


def main():
    try:
        app()
    except Exception as exc:
        log(
            "failed",
            error=type(exc).__name__,
            detail=str(exc)
            if type(exc) in (RuntimeError, ValueError)
            else "Confira os parâmetros, as séries e a conexão.",
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
