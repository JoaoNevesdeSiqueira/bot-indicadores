from pathlib import Path
from tempfile import TemporaryDirectory

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, MaxNLocator
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink

from bot.data import SERIES
from bot.summary import describe

INK = "142F43"
COLORS = {1: "007B74", 432: "3558A4", 433: "B84F26"}
SHEETS = {1: "Dólar", 432: "Selic", 433: "IPCA"}


def plot(df, settings, start, end, path):
    fig = plt.figure(figsize=(12, 8), facecolor="#F3F6F8")
    try:
        fig.text(
            0.05,
            0.925,
            "Indicadores econômicos",
            size=24,
            weight="bold",
            color="#" + INK,
        )
        fig.text(
            0.95,
            0.932,
            f"{start:%d/%m/%Y}   a   {end:%d/%m/%Y}",
            ha="right",
            size=12,
            color="#425971",
        )
        fig.text(
            0.05,
            0.884,
            "BRASIL    /    SÉRIES DO BANCO CENTRAL",
            size=10,
            color="#47637A",
            weight="bold",
        )
        for i, code in enumerate(SERIES):
            rows = df.loc[df.series == code]
            title, value, delta, _ = describe(df, code, settings)
            color = "#" + COLORS[code]
            pos = 0.645 - 0.266 * i
            fig.text(0.05, pos + 0.126, title, weight="bold", size=15, color=color)
            fig.text(0.05, pos + 0.072, value, size=11, color="#" + INK)
            fig.text(0.05, pos + 0.025, delta, size=11, color="#425971")
            ax = fig.add_axes([0.39, pos, 0.55, 0.18])
            ax.spines[:].set_visible(False)
            ax.tick_params(colors="#405970", length=0, pad=6, labelsize=9)
            ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda y, _: f"{y:.2f}".replace(".", ","))
            )
            ax.grid(axis="y", color="#E7EBEF")
            ax.set_axisbelow(True)
            if rows.empty:
                ax.set_axis_off()
                continue
            days = rows.day.tolist()
            values = rows.value.astype(float).tolist()
            if code == 433:
                ax.bar(days, values, width=17, color=color)
                ax.axhline(0, lw=0.7, color="#8799A5")
            else:
                ax.plot(
                    days,
                    values,
                    color=color,
                    lw=2,
                    drawstyle="steps-post" if code == 432 else "default",
                )
                ax.scatter(days[-1], values[-1], color=color, zorder=3, s=23)
            intervals = min(5, len(days) - 1)
            ticks = [
                days[round(j * (len(days) - 1) / max(1, intervals))]
                for j in range(intervals + 1)
            ]
            ax.set_xticks(ticks)
            ax.xaxis.set_major_formatter(
                mdates.DateFormatter("%m/%Y" if code == 433 else "%d/%m/%y", tz="UTC")
            )
        fig.text(
            0.05,
            0.035,
            "Fonte: BCB/SGS (1, 432 e 433) e IBGE.   Variações entre as duas últimas observações disponíveis.",
            size=10,
            color="#425971",
        )
        fig.savefig(path, dpi=120)
    finally:
        plt.close(fig)


def title(ws, row, values, color=INK):
    for i, v in enumerate(values, 1):
        cell = ws.cell(row, i, v)
        cell.fill = PatternFill("solid", fgColor=color)
        cell.font = Font(name="Calibri", size=12, color="FFFFFF", bold=True)
        cell.alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[row].height = 28


def workbook(df, settings, start, end, path):
    book = Workbook()
    home = book.active
    home.title = "Resumo"
    home.sheet_view.showGridLines = False
    for i, width in enumerate([28, 36, 24, 23], 1):
        home.column_dimensions[get_column_letter(i)].width = width
    home.merge_cells("A1:D1")
    title(home, 1, ["Indicadores econômicos   /   Brasil"])
    home.merge_cells("A2:D2")
    home["A2"] = (
        f"{start:%d/%m/%Y} a {end:%d/%m/%Y}   •   Selecione o indicador para abrir a série."
    )
    home.row_dimensions[2].height = 26
    title(home, 4, ["Indicador", "Última observação", "Variação", "Limite"])
    for i, code in enumerate(SERIES, 5):
        name, value, delta, alert = describe(df, code, settings)
        limit = getattr(settings, SERIES[code][2])
        label = (
            "Sem limite"
            if limit is None
            else ("Cruzado" if alert else "Sem cruzamento")
        )
        home.append([name, value, delta, label])
        home.row_dimensions[i].height = 29
        for cell in home[i]:
            cell.fill = PatternFill("solid", fgColor="EAF1F6" if i % 2 else "F6F8FA")
            cell.font = Font(
                name="Calibri",
                size=12,
                color=COLORS[code] if cell.column == 1 else INK,
                bold=cell.column == 1,
            )
            cell.alignment = Alignment(vertical="center", indent=1)
        home.cell(i, 1).hyperlink = Hyperlink(
            ref=f"A{i}", location=f"'{SHEETS[code]}'!A1"
        )
        ws = book.create_sheet(SHEETS[code])
        ws.sheet_properties.tabColor = COLORS[code]
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = "A2"
        ws.column_dimensions["A"].width = 20
        ws.column_dimensions["B"].width = 23
        title(ws, 1, ["Referência", SERIES[code][1]], COLORS[code])
        for index, row in enumerate(df.loc[df.series == code].itertuples(), 2):
            ws.append([row.day, float(row.value)])
            ws.cell(index, 1).number_format = "mm/yyyy" if code == 433 else "dd/mm/yyyy"
            ws.cell(index, 2).number_format = "0.0000" if code == 1 else "0.00"
            if index % 2 == 0:
                for col in [1, 2]:
                    ws.cell(index, col).fill = PatternFill("solid", fgColor="EDF4F7")
        ws.auto_filter.ref = ws.dimensions
        ws["D1"] = "Voltar ao resumo"
        ws["D1"].hyperlink = Hyperlink(ref="D1", location="Resumo!A1")
        ws["D1"].style = "Hyperlink"
        if ws.max_row > 1:
            chart = BarChart() if code == 433 else LineChart()
            chart.title = name + " (" + SERIES[code][1] + ")"
            chart.legend = None
            chart.width = 23
            chart.height = 11
            chart.add_data(Reference(ws, min_col=2, min_row=2, max_row=ws.max_row))
            chart.set_categories(
                Reference(ws, min_col=1, min_row=2, max_row=ws.max_row)
            )
            chart.x_axis.tickLblSkip = max(1, (ws.max_row - 1) // 8)
            chart.x_axis.numFmt = "mm/yyyy" if code == 433 else "dd/mm/yy"
            props = chart.series[0].graphicalProperties
            props.line.solidFill = COLORS[code]
            if code == 433:
                props.solidFill = COLORS[code]
            ws.add_chart(chart, "D3")
    for i, text in enumerate(
        [
            "Dólar de venda em reais. Meta Selic anual e IPCA mensal em unidades percentuais.",
            "Variação do dólar em %. Selic e IPCA em pontos percentuais. A comparação usa a observação anterior.",
            "Fonte: Banco Central do Brasil • SGS 1, 432 e 433. IPCA produzido pelo IBGE.",
        ],
        9,
    ):
        home.merge_cells(start_row=i, end_row=i, start_column=1, end_column=4)
        home.cell(i, 1, text)
        home.row_dimensions[i].height = 21
    book.save(path)


def export(df, settings, start, end):
    if df.empty:
        raise ValueError("Sem dados no período")
    folder = Path(settings.output)
    folder.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=folder) as tmp:
        png = Path(tmp) / "indicadores.png"
        xlsx = Path(tmp) / "indicadores.xlsx"
        plot(df, settings, start, end, png)
        workbook(df, settings, start, end, xlsx)
        xlsx.replace(folder / xlsx.name)
        png.replace(folder / png.name)
