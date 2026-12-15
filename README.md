# ![Indicadores econômicos](docs/img/cover.svg)

Automação em Python para acompanhar o dólar comercial, a meta Selic e o IPCA sem copiar cotações para uma planilha todos os dias. O robô consulta o Banco Central, atualiza o histórico local e gera um boletim em Excel e PNG. O envio por Telegram é opcional.

[![Testes e Docker](https://github.com/JoaoNevesdeSiqueira/bot-indicadores/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/JoaoNevesdeSiqueira/bot-indicadores/actions/workflows/test.yml)

**Amostra de 14/12/2026** · [Ver os gráficos](docs/img/indicadores-2026-12-14.png) · [Baixar a planilha Excel](https://github.com/JoaoNevesdeSiqueira/bot-indicadores/raw/main/docs/indicadores-2026-12-14.xlsx)

[![Python 3.13](https://img.shields.io/badge/Python-3.13-286692)](pyproject.toml) [![SQLite](https://img.shields.io/badge/SQLite-SQLAlchemy-156760)](bot/data.py) [![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-285743)](LICENSE) · [English](README.en.md)

![Prévia da saída local de 14/12/2026, sem envio](docs/img/previa.gif)

A animação reproduz a saída do comando de prévia para o intervalo de 15/12/2025 a 14/12/2026. Os dados são históricos. Cada linha mostra sua própria referência porque o IPCA é mensal e o dólar pode ficar sem cotação em dias não úteis.

## Como usar

Com Docker e Compose, rode `docker compose up --build`. O primeiro serviço coleta os dados. Depois que ele termina com sucesso, o segundo gera os arquivos em `saida/`. Ambos encerram ao concluir. A pasta continua no computador.

Para usar a CLI diretamente, instale [uv](https://docs.astral.sh/uv/) e execute na raiz do projeto.

```sh
uv sync --locked
uv run python -m bot coletar --exigir-todas
uv run python -m bot relatorio
uv run python -m bot enviar
```

O último comando mostra uma prévia local. Para usar um período específico, acrescente `--inicio 2025-12-15 --fim 2026-12-14` aos três comandos do robô. O intervalo padrão cobre 365 dias até hoje em São Paulo. As datas são inclusivas. Os relatórios e a prévia usam apenas o SQLite já coletado.

| Arquivo | Conteúdo |
| --- | --- |
| saida/indicadores.xlsx | Resumo com links internos e três planilhas com filtros e gráficos editáveis |
| saida/indicadores.png | Comparação visual em três escalas independentes |
| saida/sgs.sqlite | Histórico por série e data, além dos registros de entrega confirmada |

## Fontes e leitura

| Série do Banco Central | Frequência | Variação |
| --- | --- | --- |
| [1 · Dólar americano de venda](https://dadosabertos.bcb.gov.br/dataset/1-taxa-de-cambio---livre---dolar-americano-venda---diario) | Dia com cotação | Mudança relativa em % |
| [432 · Meta Selic](https://dadosabertos.bcb.gov.br/dataset/432-taxa-de-juros---meta-selic-definida-pelo-copom) | Diária, taxa anual | Diferença em pontos percentuais |
| [433 · IPCA, produzido pelo IBGE](https://www3.bcb.gov.br/sgspub/consultarvalores/consultarValoresSeries.do?method=consultarSeries&series=433) | Mensal | Diferença em pontos percentuais |

A comparação usa as duas últimas observações disponíveis no intervalo, sem preencher lacunas com zeros. Com uma só observação, a variação fica indisponível. O SGS pode devolver o primeiro dia do mês inicial mesmo quando a consulta começa no meio do mês. Nesse caso, o robô exclui a referência anterior ao início informado.

## Como os dados circulam

```mermaid
flowchart LR
    B[BCB SGS] --> H[HTTPX e Tenacity]
    H --> V[Validação Pydantic]
    V --> D[(SQLite)]
    D --> P[pandas]
    P --> X[Excel e PNG]
    P --> S[Resumo e alertas]
    S --> T[Telegram opcional]
    T -->|Entrega confirmada| D
```

```mermaid
erDiagram
    points {
        int series PK
        date day PK
        numeric value
    }
    receipts {
        text destination PK
        text event PK
    }
```

- [Coleta](bot/data.py). Janelas consecutivas de até 3.650 dias respeitam o limite de dez anos. Cada leitura tem timeout de 25 segundos por etapa de rede. Erros transitórios admitem três tentativas com espera exponencial. O robô registra eventos JSON no stderr.
- **Consistência.** Uma transação atualiza valores revisados pela fonte sem duplicar datas. A opção `--exigir-todas` protege a rotina diária contra uma série vazia. Omita essa opção se estiver investigando um dia sem publicação.
- [Relatório](bot/report.py). O pandas organiza os dados. O openpyxl cria o arquivo Excel e o matplotlib desenha o PNG. A publicação substitui os arquivos após gerar os dois em pasta temporária.
- [Envio](bot/summary.py). O registro de entrega fica separado das observações e usa um identificador de destino derivado por HMAC. A confirmação evita outra entrega para o mesmo destino e data final no mesmo banco. Se a conexão cair durante o envio, confira o chat antes de repetir. O servidor pode ter recebido a mensagem antes da interrupção.

## Telegram e agendamento

Copie `.env.example` para `.env` localmente. Configure o token do bot e o identificador do chat autorizado. Não inclua os valores em commits, capturas ou logs. Para uma entrega real, execute `uv run python -m bot enviar --confirmar`. Consulte a [API oficial do Telegram](https://core.telegram.org/bots/api#sendmessage).

Os limites opcionais USD_LIMIT, SELIC_LIMIT e IPCA_LIMIT usam ponto decimal. Um alerta aparece quando a observação anterior era menor ou igual ao limite e a atual é maior. O mesmo cruzamento não volta a ser anunciado nos próximos boletins enquanto o banco e as credenciais forem mantidos.

O [fluxo diário](.github/workflows/daily.yml) está configurado para 22h17 UTC, 19h17 em Brasília. Após a publicação na branch main, use Actions → Daily bulletin → Run workflow para conferir a prévia e baixar os arquivos. O acionamento manual nunca envia mensagens. Para habilitar o envio agendado, configure no GitHub:

1. Em Settings → Secrets and variables → Actions, cadastre TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID como secrets.
2. Cadastre os limites como variables e confira a prévia.
3. Defina a variável ENABLE_TELEGRAM como true somente para um destino autorizado.

O cache do Actions reaproveita o SQLite entre execuções. Se o cache expirar, a janela histórica será reconstruída e os registros anteriores de entrega podem ser perdidos. Para uma garantia durável de não repetição entre máquinas, seria necessário armazenamento persistente compartilhado.

## Validação

```sh
uv run ruff check .
uv run ruff format --check .
uv run pytest -q --cov=bot --cov-report=term --cov-report=xml --cov-fail-under=80
```

Nos [testes](tests/), o pytest-socket bloqueia conexões e o HTTPX recebe respostas simuladas. O [CI](.github/workflows/test.yml) separa esses testes da coleta agendada. Em 14/12/2026, a instalação local limpa passou em 23 testes com cobertura de 93,42%. Duas coletas reais do mesmo período mantiveram 625 observações, incluindo 249 cotações, 365 metas diárias e 11 referências mensais. A [execução manual no GitHub Actions](https://github.com/JoaoNevesdeSiqueira/bot-indicadores/actions/runs/49400417191) reproduziu os valores das quatro abas. O envio pelo Telegram depende de configuração e foi testado com respostas simuladas.

## Próximas melhorias

1. Sinalizar atrasos de publicação com calendários específicos de cada série.
2. Adicionar armazenamento persistente para compartilhar confirmações entre executores.

[João Pedro Neves de Siqueira](https://github.com/JoaoNevesdeSiqueira) · [Histórico](CHANGELOG.md). A licença MIT cobre o código. Os dados e metadados pertencem às fontes indicadas.
