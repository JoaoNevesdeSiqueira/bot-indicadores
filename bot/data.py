import json
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import (
    URL,
    Column,
    Date,
    Integer,
    MetaData,
    Numeric,
    Table,
    create_engine,
    select,
)
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.pool import NullPool
from tenacity import (
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )
    output: Path = Path("saida")
    usd_limit: Decimal | None = None
    selic_limit: Decimal | None = None
    ipca_limit: Decimal | None = None


SERIES = {
    1: ("Dólar comercial", "R$", "usd_limit"),
    432: ("Meta Selic", "% a.a.", "selic_limit"),
    433: ("IPCA", "% a.m.", "ipca_limit"),
}


class Point(BaseModel):
    data: date
    valor: Decimal = Field(max_digits=18, decimal_places=8, allow_inf_nan=False)

    @field_validator("data", mode="before")
    @classmethod
    def parse_day(cls, value):
        return datetime.strptime(str(value), "%d/%m/%Y").date()


def today():
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


def log(event, **fields):
    print(
        json.dumps(dict(event=event, **fields), ensure_ascii=False, default=str),
        file=sys.stderr,
    )


def windows(start, end):
    if start > end:
        raise ValueError("Período invertido")
    while start <= end:
        # A conservative cap also works across leap years.
        last = start + timedelta(days=min(3649, (end - start).days))
        yield start, last
        if last == end:
            break
        start = last + timedelta(days=1)


class TemporaryError(Exception):
    pass


def fetch(client, code, start, end):
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados"
        f"?formato=json&dataInicial={start:%d/%m/%Y}&dataFinal={end:%d/%m/%Y}"
    )
    for attempt in Retrying(
        stop=stop_after_attempt(3),
        wait=wait_exponential(min=1, max=4),
        retry=retry_if_exception_type((httpx.TransportError, TemporaryError)),
        reraise=True,
        before_sleep=lambda s: log("retry", series=code, attempt=s.attempt_number),
    ):
        with attempt:
            r = client.get(url, timeout=25)
            if r.status_code in (408, 429) or r.status_code >= 500:
                raise TemporaryError(f"BCB HTTP {r.status_code}")
            if r.status_code == 204 or (
                r.status_code == 404 and "valor não encontrado" in r.text.lower()
            ):
                return []
            r.raise_for_status()
            payload = r.json()
            if not isinstance(payload, list):
                raise ValueError("Formato inesperado")
            points = [Point.model_validate(v) for v in payload]
            # SGS rounds the first month of IPCA down even for a mid-month filter.
            if code == 433 and start.day != 1:
                points = [p for p in points if p.data != start.replace(day=1)]
            if any(not start <= v.data <= end for v in points):
                raise ValueError("Data fora do filtro")
            return points


metadata = MetaData()
points = Table(
    "points",
    metadata,
    Column("series", Integer, primary_key=True),
    Column("day", Date, primary_key=True),
    Column("value", Numeric(18, 8), nullable=False),
)


def database(folder):
    folder.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        URL.create("sqlite", database=str(folder / "sgs.sqlite")), poolclass=NullPool
    )
    metadata.create_all(engine)
    return engine


def collect(engine, client, start, end, require_all=False):
    batch = {}
    for code in SERIES:
        for left, right in windows(start, end):
            page = fetch(client, code, left, right)
            log("page", series=code, start=left, end=right, count=len(page))
            for point in page:
                key = (code, point.data)
                if key in batch and batch[key] != point.valor:
                    raise ValueError("Valores conflitantes")
                batch[key] = point.valor
    if require_all and {key[0] for key in batch} != set(SERIES):
        raise ValueError("Coleta incompleta. A execução diária exige todas as séries.")
    if batch:
        stmt = insert(points)
        with engine.begin() as conn:
            conn.execute(
                stmt.on_conflict_do_update(
                    index_elements=["series", "day"],
                    set_={"value": stmt.excluded.value},
                    where=points.c.value != stmt.excluded.value,
                ),
                [dict(series=k[0], day=k[1], value=v) for k, v in batch.items()],
            )
    return len(batch)


def read(engine, start, end):
    if start > end:
        raise ValueError("Período invertido")
    with engine.connect() as conn:
        return pd.read_sql(
            select(points)
            .where(points.c.day.between(start, end))
            .order_by(points.c.series, points.c.day),
            conn,
            coerce_float=False,
        )
