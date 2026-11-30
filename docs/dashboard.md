# Dashboard

> Issues [#20](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/20) (KPIs e métricas),
> [#21](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/21) (conexão com a Gold) e
> [#22](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/22) (dashboard One Page View).

![Página Visão geral do dashboard, ano de 2025](img/dashboard/visao_geral.png)

O dashboard é um relatório do Power BI salvo como projeto (`.pbip`) na pasta `Power BI/`. Nesse formato o modelo
semântico fica em TMDL e o relatório em PBIR, ambos em texto, então as mudanças aparecem no Git como qualquer outro
arquivo do repositório.

| Pasta | Conteúdo |
| --- | --- |
| `Power BI/dashboard_amrec.pbip` | Arquivo que se abre no Power BI Desktop |
| `Power BI/dashboard_amrec.SemanticModel/` | Modelo: tabelas, relacionamentos e medidas (TMDL) |
| `Power BI/dashboard_amrec.Report/` | Páginas, visuais e o tema `AMREC.json` (PBIR) |

O cache de dados (`.pbi/cache.abf`) e as configurações locais (`.pbi/localSettings.json`) ficam fora do Git.

## Conexão com a Gold

O Power BI lê as tabelas Delta direto do Azure Data Lake Storage, sem banco intermediário:

```text
https://amreclakekm.dfs.core.windows.net/datalake-amrec/gold/<tabela>/
```

O endereço base está no parâmetro `UrlGold`, e cada tabela é lida com `DeltaLake.Table`. A barra no fim do endereço
é obrigatória: sem ela o conector responde "Não há tabela Delta válida neste local".

```powerquery
let
    Pasta = AzureStorage.DataLake(UrlGold & "/fato_empenho/", [HierarchicalNavigation = true]),
    Tabela = DeltaLake.Table(Pasta)
in
    Tabela
```

`DeltaLake.Table` lê só os arquivos da versão atual de cada tabela. Ler os `.parquet` da pasta diretamente
duplicaria valores, porque o `MERGE` da Gold deixa arquivos de versões antigas.

### Como abrir

1. Abrir `Power BI/dashboard_amrec.pbip` no Power BI Desktop.
2. Clicar em **Atualizar**. Na primeira vez o Power BI pede a credencial: escolher **Chave da conta** e informar a
   chave de acesso da conta `amreclakekm` (Azure: amreclakekm → Segurança + rede → Chaves de acesso). Aplicar a
   credencial no nível `https://amreclakekm.dfs.core.windows.net/` para valer para todas as tabelas.

## Modelo semântico

O modelo usa as tabelas da Gold sem tabelas auxiliares criadas no Power BI. Os filtros de ano e município vêm da
`dim_data` e da `dim_municipio`, e os indicadores são medidas sobre o fato. As tabelas `agg_` da Gold não são
usadas: elas repetiriam no Power BI uma lógica que as medidas já calculam a partir do fato.

```text
                      dim_data
                          │
fato_populacao ── dim_municipio ── fato_empenho ── dim_funcao          Medidas
                          │
                 dim_elemento_despesa
```

| Decisão | Motivo |
| --- | --- |
| `fato_populacao` filtrada por ano com `TREATAS` | O grão é município × ano, sem chave de data; o ano escolhido na `dim_data` é aplicado por relacionamento virtual |
| `dim_data` marcada como tabela de datas e data/hora automática desligada | Evita as tabelas de data ocultas que o Power BI cria para cada coluna de data |
| Tabela `Medidas` separada, com pastas (Base, KPIs, Comparação, Gráficos, Formatação) | Medidas num só lugar, reaproveitadas umas pelas outras |
| Agregação implícita desligada e colunas técnicas ocultas (`sk_*`, colunas de SCD2, valores do fato) | Todo número do relatório sai de uma medida documentada |
| `ordem_area` calculada no Power Query da `dim_funcao` | Ordena as áreas (Educação, Saúde, Urbanismo, Administração, Outras); em DAX ela criaria dependência circular com a coluna `area` |

## Indicadores

Os quatro KPIs seguem as fórmulas definidas em [Camada Gold](gold.md#indicadores), calculadas sobre o fato.

| KPI | Medida |
| --- | --- |
| Total empenhado | `SUM ( fato_empenho[valor_empenhado] )` |
| Empenhado por habitante | `DIVIDE ( [Empenhado], [População] )` |
| % do empenhado com pessoal | `DIVIDE ( CALCULATE ( [Empenhado], KEEPFILTERS ( dim_elemento_despesa[grupo_despesa] = "Pessoal" ) ), [Empenhado] )` |
| % do empenhado com saúde | `DIVIDE ( CALCULATE ( [Empenhado], KEEPFILTERS ( dim_funcao[area] = "Saúde" ) ), [Empenhado com função informada] )` |

O denominador do % com saúde é só o empenhado com função informada, para que Treviso e Morro da Fumaça (Atende.net,
sem função) não reduzam o percentual.

### Comparação com o ano anterior

Cada KPI mostra a variação em relação ao ano anterior: relativa (%) nos valores e em pontos percentuais (p.p.) nos
percentuais. O filtro de ano aceita um ano por vez.

O ano corrente é parcial, então ele é comparado com o **mesmo período** do ano anterior, e não com o ano inteiro.
A data de corte é a coleta mais antiga entre os municípios (`dim_municipio[data_coleta]`, versões atuais); nos anos
fechados é 31/12.

```dax
CALCULATE (
    [Empenhado],
    REMOVEFILTERS ( dim_data ),
    DATESBETWEEN ( dim_data[data], DATE ( Ano - 1, 1, 1 ), EDATE ( Corte, -12 ) )
)
```

| Ano | Total empenhado | Comparação |
| --- | --- | --- |
| 2023 | R$ 2.556.957.857 | Sem ano anterior para comparar |
| 2024 | R$ 2.755.116.697 | ▲ 7,7% vs 2023 |
| 2025 | R$ 2.906.831.009 | ▲ 5,5% vs 2024 |
| 2026 | R$ 3.269.305.554 | ▲ 29,0% vs 2025 até 17/11 |

As variações aparecem em cinza, sem verde ou vermelho: gastar mais ou menos não é, por si só, bom ou ruim.

## Gráficos

### Empenhado por município e grupo de despesa

Barras empilhadas por município, com o grupo de despesa (`dim_elemento_despesa[grupo_despesa]`) como série e o
total de cada município na ponta. A medida é `Empenhado em milhões de reais` (`[Empenhado] / 1.000.000`), para que
os rótulos fiquem sem sigla; a unidade está no título e o valor completo aparece no tooltip.

| Grupo | Cor |
| --- | --- |
| Pessoal | `#1B64BE` |
| Custeio | `#00A888` |
| Investimento | `#E76624` |
| Outros | `#9AA3AE` |

A cor acompanha o grupo, não a posição: um filtro que remova um grupo não muda a cor dos outros. A paleta foi
conferida para daltonismo (protanopia, deuteranopia e tritanopia) e contraste com o fundo.

### Gasto por habitante por área

Tabela de calor com os municípios nas linhas e as áreas nas colunas. Cada célula é o gasto por habitante do município
na área:

```dax
DIVIDE ( [Empenhado com função informada], [População com função informada] )
```

A cor compara a célula com a **mediana dos municípios** na mesma área, em cinco faixas:

| Faixa | Gasto em relação à mediana |
| --- | --- |
| bem abaixo | menos de 80% |
| abaixo | 80% a 95% |
| na mediana | 95% a 105% |
| acima | 105% a 120% |
| bem acima | mais de 120% |

A referência é a mediana, e não a média ponderada pela população, porque a pergunta da tabela é como um município se
compara com os outros. Na média ponderada Criciúma tem metade do peso (227 mil de 450 mil habitantes) e a referência
passaria a ser, na prática, Criciúma. Municípios sem nenhum empenho registrado numa área ficam fora da mediana. Para
ordenar os municípios por uma área, basta clicar no nome da coluna.

Ao passar o mouse numa célula, um tooltip (página `Tooltip - composição da área`) mostra as funções de governo que
compõem o valor, também por habitante. As barras somam o valor da célula. Na linha da mediana, o tooltip mostra a
composição da região inteira.

O que entra em cada área:

| Área | Funções (código nacional, Portaria MOG 42/1999) |
| --- | --- |
| Educação | 12 |
| Saúde | 10 |
| Urbanismo | 15 |
| Administração | 4 |
| Outras | Demais funções. Em 2025, as maiores são Transporte, Assistência Social, Saneamento, Encargos Especiais e Desporto e Lazer |

Cliques na tabela não filtram os KPIs nem o gráfico de municípios: um clique numa célula filtraria também a área e
mudaria, por exemplo, o % com saúde.

## Limitações dos dados

Estas limitações estão escritas no rodapé da barra lateral do dashboard.

| Limitação | Efeito no dashboard |
| --- | --- |
| Treviso e Morro da Fumaça (Atende.net) não informam a função de governo | Ficam fora do % com saúde e da tabela de calor |
| O Fundo Municipal de Saúde de Urussanga tem 1.212 empenhos em 2023, 148 em 2024 e nenhum em 2025 e 2026 | Urussanga aparece sem gasto com saúde a partir de 2025 e fica fora da mediana de saúde. É lacuna de coleta, não gasto zero |
| Criciúma não tem empenhos de Previdência Social, Transporte nem Encargos Especiais | A área "Outras" de Criciúma fica abaixo do real. Indica entidades (como o regime próprio de previdência) que a coleta não capturou |
| O mapeamento elemento → grupo de despesa ainda é o provisório (ver [Camada Gold](gold.md)) | Elementos ambíguos (41, 42, 70, 91 e 92) ficam em "Outros" |
| 2026 é parcial (coleta de 16 e 17/11/2026) | O ano é comparado com o mesmo período de 2025 |
