# Camada Gold

> Issues [#16](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/16) (modelagem dimensional),
> [#17](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/17) (dimensões SCD tipo 2) e
> [#18](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/18) (carga incremental dos fatos).
> As fórmulas dos indicadores atendem à [#20](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/20).

A Gold fica no Azure Data Lake Storage, em `gold/<tabela>`, e é gerada por dois scripts, que rodam depois da Silver:

| Ordem | Script | O que faz |
| --- | --- | --- |
| 1 | `pipeline/06_gold_dimensoes.py` | Dimensões (SCD tipo 2) e `dim_data` |
| 2 | `pipeline/07_gold_fatos.py` | `fato_empenho` (incremental), `fato_populacao` e as tabelas do dashboard |

Os dois usam arquivos de referência da pasta `referencia/` do repositório, que os scripts copiam para
`referencia/` no lake:

| Arquivo | Conteúdo |
| --- | --- |
| `populacao_municipio.csv` | População do IBGE por município e ano (`ibge, ano, populacao, fonte`) |
| `elemento_grupo.csv` | Grupo de natureza de despesa de cada elemento, gerado por `scripts/elemento_grupo.py` |

## Modelo dimensional

O modelo é uma estrela centrada no empenho. Os indicadores do grupo são todos sobre o valor empenhado, por
isso liquidação, pagamento, retenção, documento fiscal, item, diária e extraorçamentário ficam fora da Gold
por enquanto.

```text
                      dim_data
                  (sk_data = yyyymmdd)
                          │
   dim_municipio ──── fato_empenho ──── dim_funcao
   (SCD2, ibge)      (1 linha por      (SCD2, codigo; área)
         │            empenho)
         │                │
   fato_populacao   dim_elemento_despesa
 (município × ano)  (SCD2, codigo; grupo)
```

| Tabela | Grão | Chaves e colunas | Carga |
| --- | --- | --- | --- |
| `fato_empenho` | um empenho | `id_empenho`, `sk_data`, `sk_municipio`, `sk_funcao`, `sk_elemento`, `ano`, `entidade`, `numero`, `elemento_inferido`, `valor_original`, `valor_anulado`, `valor_empenhado`, `_processado_gold_em` | incremental (MERGE por `id_empenho`) |
| `fato_populacao` | município × ano | `sk_municipio`, `ano`, `populacao`, `fonte` | recriada do CSV |
| `dim_municipio` | versão de um município | `sk_municipio`, `ibge`, `nome`, `fonte`, `data_coleta` + colunas SCD2 | SCD tipo 2 |
| `dim_funcao` | versão de uma função | `sk_funcao`, `codigo`, `nome`, `area` + colunas SCD2 | SCD tipo 2 |
| `dim_elemento_despesa` | versão de um elemento | `sk_elemento`, `codigo`, `nome`, `grupo_despesa` + colunas SCD2 | SCD tipo 2 |
| `dim_data` | dia (2023 a 2026) | `sk_data`, `data`, `ano`, `trimestre`, `mes`, `ano_mes` | recriada |
| `agg_empenhado_municipio_ano` | município × ano | `populacao`, `empenhos`, `empenhado_total`, `_pessoal`, `_custeio`, `_investimento`, `_outros_grupos`, `_com_funcao`, `_saude` | recriada |
| `agg_empenhado_area` | município × ano × área | `area`, `empenhado`, `populacao` | recriada |

As duas tabelas `agg_` existem para o dashboard. Nelas a população aparece **uma vez por município e ano**
(ou por município, ano e área). Se ela fosse repetida em cada empenho, a soma no dashboard multiplicaria a
população e o valor por habitante sairia errado.

## Dimensões com SCD tipo 2

Cada dimensão tem as colunas:

| Coluna | Significado |
| --- | --- |
| `sk_*` | Chave substituta, calculada no `06` como a maior `sk` existente + 1, 2, 3... |
| `data_inicio` | Início da validade da versão. A primeira versão de cada chave vale desde 1900-01-01, para que empenhos anteriores à primeira carga encontrem uma versão |
| `data_fim` | Fim da validade. A versão atual tem 9999-12-31 |
| `registro_atual` | Verdadeiro só na versão atual |
| `hash_atributos` | SHA-256 dos atributos rastreados, usado para detectar mudança |

A cada execução, o `06` compara a Silver com a versão atual de cada chave (as dimensões têm 12, 28 e 50
linhas, então a comparação é feita sobre a Silver inteira). Quando o hash muda, um único `MERGE` do Delta:

1. fecha a versão atual (`data_fim` = `atualizado_em` da origem, `registro_atual` = falso);
2. insere a nova versão, com `data_inicio` = `atualizado_em` da origem.

Isso segue o padrão de *staged updates* do Delta Lake: as linhas alteradas entram duas vezes no MERGE, uma
com a chave (para fechar a versão antiga) e outra com a chave nula (para não casar com nada e ser inserida).

**Membro desconhecido:** `dim_funcao` e `dim_elemento_despesa` têm a linha `sk = -1`. Ela é usada pelos
empenhos sem função (todo o Atende.net) ou sem elemento.

O fato aponta para a versão da dimensão **válida na data de emissão do empenho**.

O fim do `06` confere que cada chave tem exatamente uma versão atual, que as versões de uma chave não se
sobrepõem no tempo e que nenhuma `sk` se repete; se não, a execução para com erro.

## Carga incremental do fato

Um empenho precisa ser recalculado quando ele mesmo muda ou quando recebe uma anulação. A tabela
`controle/controle_gold` guarda, para cada tabela da Silver lida, o maior `_processado_silver_em` já
aplicado (o *watermark*):

| Coluna | Significado |
| --- | --- |
| `tabela_gold` | `fato_empenho` |
| `tabela_silver` | `empenho` ou `anulacao_empenho` |
| `execucao_gold` | Identificador da execução (UTC) |
| `watermark` | Maior `_processado_silver_em` lido |
| `linhas_lidas` | Linhas da Silver lidas nesta execução |
| `processado_em` | Momento da gravação |

A cada execução, o `07`:

1. lê as linhas de `empenho` e `anulacao_empenho` com `_processado_silver_em` maior que o watermark (todas, na
   primeira execução);
2. junta os `id_empenho` afetados e recalcula só esses empenhos, somando todas as anulações de cada um;
3. faz `MERGE` no `fato_empenho` por `id_empenho`;
4. grava o novo watermark em `controle_gold`. O controle só é gravado depois do MERGE: se algo falhar antes,
   a próxima execução relê as mesmas linhas.

As tabelas `fato_populacao`, `agg_empenhado_municipio_ano` e `agg_empenhado_area` são pequenas e são recriadas
a cada execução a partir do fato inteiro.

O fim do `07` confere que o fato tem o mesmo número de empenhos e o mesmo valor original da Silver, que nenhum
empenho ficou sem município, que as tabelas `agg_` somam o mesmo empenhado que o fato e que todo município e
ano tem população. Se algo não bater, a execução para com erro.

## Regras de negócio

### Empenhado

**Empenhado = valor original do empenho − soma das anulações** (`anulacao_empenho`). As anulações só são
publicadas pelos municípios que usam o Betha; no Atende.net o empenhado é o valor original.

### Grupo de despesa (pessoal, custeio e investimento)

A origem guarda só o elemento de despesa (2 dígitos). O grupo de natureza de despesa é o 2º dígito do
`mascaraElemento` do Betha, que o tratamento descartou. Por isso a Gold usa um mapeamento elemento → grupo,
gerado por `scripts/elemento_grupo.py` a partir dos brutos do Betha (`dados/brutos/amrec/*/execucao_detalhada.jsonl`):
para cada elemento, o script escolhe o grupo que concentra mais valor empenhado e marca como `ambiguo` o elemento
em que esse grupo cobre menos de 95% dos empenhos ou do valor.

| Grupo | Rótulo na Gold |
| --- | --- |
| 1 — Pessoal e encargos sociais | Pessoal |
| 3 — Outras despesas correntes | Custeio |
| 4 — Investimentos | Investimento |
| 2 (juros), 5 (inversões), 6 (amortização) e sem elemento | Outros |

!!! warning "Mapeamento provisório"
    O `elemento_grupo.csv` versionado é provisório: foi montado pela Portaria Interministerial 163/2001 e
    contém só os elementos inequívocos. Elementos como 41, 42, 70, 91 e 92 ficam em "Outros" até que o
    arquivo seja gerado com `python scripts/elemento_grupo.py` por quem tem os brutos do Betha.

### Área

A área vem do código nacional da função (Portaria MOG 42/1999):

| Função | Área |
| --- | --- |
| 10 | Saúde |
| 12 | Educação |
| 15 | Urbanismo |
| 4 | Administração |
| demais | Outras |
| sem função | Não informada |

O Atende.net (Treviso, 4218350, e Morro da Fumaça, 4211207) não publica a função, então todos os empenhos
desses municípios ficam em "Não informada".

### População

A população vem do IBGE (SIDRA, tabela 6579, estimativas de 2024 a 2026). O IBGE não publicou estimativa para
2023, então 2023 usa o Censo 2022. É um dado externo pequeno (48 linhas); por isso entra direto na Gold, sem
passar pelo banco de origem.

## Indicadores

Todos usam `agg_empenhado_municipio_ano`, filtrada pelo ano escolhido (padrão: 2025, porque 2026 é parcial).

| Indicador | Fórmula |
| --- | --- |
| Total empenhado | `SUM(empenhado_total)` |
| Empenhado por habitante | `SUM(empenhado_total) / SUM(populacao)` |
| % do empenhado com pessoal | `SUM(empenhado_pessoal) / SUM(empenhado_total)` |
| % do empenhado com saúde | `SUM(empenhado_saude) / SUM(empenhado_com_funcao)` |

O % com saúde usa como denominador só o empenhado dos municípios que informam a função; senão, Treviso e
Morro da Fumaça entrariam no total e reduziriam o percentual.

```sql
SELECT SUM(empenhado_total)                              AS total_empenhado,
       SUM(empenhado_total) / SUM(populacao)             AS empenhado_por_habitante,
       SUM(empenhado_pessoal) / SUM(empenhado_total)     AS pct_pessoal,
       SUM(empenhado_saude) / SUM(empenhado_com_funcao)  AS pct_saude
FROM agg_empenhado_municipio_ano
WHERE ano = 2025;
```

### Gráficos

| Gráfico | Tabela | Como montar |
| --- | --- | --- |
| Empenhado por município em pessoal, custeio e investimento | `agg_empenhado_municipio_ano` | Barras empilhadas por `municipio` com `empenhado_pessoal`, `empenhado_custeio`, `empenhado_investimento` e `empenhado_outros_grupos`; total = `empenhado_total` |
| Gasto por habitante por área | `agg_empenhado_area` | `SUM(empenhado) / SUM(populacao)` por `area`, com filtro de área; excluir `area = 'Não informada'` |

## Avisos para o dashboard

- As anulações só existem no Betha; no Atende.net o empenhado é o valor original.
- Treviso e Morro da Fumaça não informam a função: ficam fora do % com saúde e do gráfico por área.
- 2026 é parcial (coleta de 16 e 17/11/2026).
- Exclusões na origem não se propagam pelo pipeline (limitação de todas as camadas).

## Como rodar

Os dois scripts são as tarefas `gold_dimensoes` e `gold_fatos` da DAG `amrec_pipeline`, depois da `silver`. Para
rodar só a Gold, com a Silver em dia:

```bash
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/06_gold_dimensoes.py
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/07_gold_fatos.py
```

Os CSVs de `referencia/` são copiados para o lake pelos próprios scripts. Depois de gerar um `elemento_grupo.csv`
novo, basta rodar o `06` e o `07` de novo.

## Testes

| Issue | Alteração na origem (Neon) | Resultado esperado depois de rodar a DAG |
| --- | --- | --- |
| #17 | `UPDATE origem.municipio SET data_coleta = current_date WHERE ibge = '4218350';` | `dim_municipio` com duas versões de Treviso: a antiga fechada e a nova com `registro_atual` verdadeiro |
| #18 | `UPDATE origem.empenho SET historico = historico \|\| ' ' WHERE id_empenho = 1;` | "1 empenho(s) recalculado(s)" no `07` e uma nova linha por tabela da Silver em `controle/controle_gold` |

Além disso, o `pipeline/08_testes_gold.py` confere a Gold inteira no fim de cada execução da DAG (ver
[Testes da Gold](azure.md#testes-da-gold)).

## Resultados

Primeira carga da Gold no Azure em 27/11/2026, com o `elemento_grupo.csv` provisório.

### Carga inicial

| Tabela | Resultado |
| --- | --- |
| `dim_municipio` | 12 municípios |
| `dim_funcao` | 28 funções + membro −1 |
| `dim_elemento_despesa` | 50 elementos + membro −1 (Custeio 16, Investimento 2, Pessoal 9, Outros 24) |
| `dim_data` | 1.461 dias (2023 a 2026) |
| `fato_empenho` | 458.797 empenhos, empenhado total R$ 11.488.211.116,97 (2023 a 2026) |

As conferências do `06` e do `07` passaram: uma versão atual por chave, `sk` única, e o fato com o mesmo número de
empenhos e o mesmo valor da Silver. Do valor empenhado, 6,1% está sem função (Treviso e Morro da Fumaça, do
Atende.net) e 0,1% está sem elemento.

![Dimensões da Gold no Azure](img/azure/gold_dimensoes_azure.png)

![Fatos da Gold no Azure](img/azure/gold_fatos_azure.png)

### Indicadores de 2025

| Indicador | Valor |
| --- | --- |
| Total empenhado | R$ 2.906.831.009,20 |
| Empenhado por habitante | R$ 6.134,51 |
| % do empenhado com pessoal | 40,9% |
| % do empenhado com saúde | 22,1% |

O % com pessoal tende a subir quando o `elemento_grupo.csv` definitivo for gerado, porque hoje elementos
ambíguos (como 91 e 92) ficam em "Outros". Os mesmos valores aparecem no [Dashboard](dashboard.md).

### Teste da #17: histórico SCD tipo 2

Em 28/11/2026, depois do `UPDATE` em `origem.municipio` (Treviso) e de rodar a DAG, a `dim_municipio` passou a ter
duas versões de Treviso (horários em UTC):

| `sk_municipio` | `data_coleta` | `data_inicio` | `data_fim` | `registro_atual` |
| --- | --- | --- | --- | --- |
| 10 | 2026-11-24 | 1900-01-01 00:00 | 2026-11-28 22:54 | falso |
| 13 | 2026-11-28 | 2026-11-28 22:54 | 9999-12-31 00:00 | verdadeiro |

A versão antiga foi fechada no momento da alteração na origem, e a nova vale a partir dele. O roteiro completo está
em [Teste com UPDATE no Neon](azure.md#teste-com-update-no-neon-scd-tipo-2-e-carga-incremental).

### Carga incremental do fato

Rodado de novo sem mudanças na origem, o `07` leu 0 linhas de `empenho` e de `anulacao_empenho` e recalculou 0
empenhos; o total continuou R$ 11.488.211.116,97.

![Reexecução do 07 sem mudanças](img/azure/gold_fatos_azure_reexecucao.png)
