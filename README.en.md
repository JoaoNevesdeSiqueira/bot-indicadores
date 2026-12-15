# ![Brazilian economic indicators](docs/img/cover-en.svg)

[View the charts](docs/img/indicadores-2026-12-14.png) · [Download the Excel sample](https://github.com/JoaoNevesdeSiqueira/bot-indicadores/raw/main/docs/indicadores-2026-12-14.xlsx)

A Python 3.13 CLI that collects USD/BRL selling rates, the Selic target and monthly IPCA from the Central Bank of Brazil. It updates SQLite by series and date, creates an Excel workbook and PNG chart, and previews a Telegram bulletin with optional threshold alerts.

Run `docker compose up --build` to collect data and generate files in `saida/`. Alternatively, run `uv sync --locked`, then `uv run python -m bot coletar --exigir-todas`, `uv run python -m bot relatorio` and `uv run python -m bot enviar`. Delivery requires explicit confirmation. The scheduled workflow is separate from the offline test suite.

See [Portuguese documentation](README.md) for data sources, alert semantics and operational limits.
