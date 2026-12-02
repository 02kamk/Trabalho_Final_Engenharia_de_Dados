---
hide:
  - navigation
---

# Despesas públicas da AMREC

Trabalho final da disciplina de Engenharia de Dados do curso de Engenharia de Software da UNISATC.

O projeto reúne as **despesas públicas dos 12 municípios da Associação dos Municípios da Região Carbonífera
(AMREC)**, em Santa Catarina, de 2023 a 2026. Os dados são coletados nos portais de transparência, carregados num
banco PostgreSQL e levados por um pipeline com **Airflow** e **Spark** até um data lake em camadas no **Azure Data
Lake Storage**, com **Delta Lake**. A camada Gold alimenta um dashboard no **Power BI**.

<div class="grid cards numeros" markdown>

-   **12** municípios

    ---

    Betha (10) e Atende.net (Treviso e Morro da Fumaça)

-   **3,4 milhões** de linhas

    ---

    15 tabelas em 3FN no banco de origem (Neon)

-   **4 camadas** no lake

    ---

    Landing, Bronze, Silver e Gold, com carga incremental

-   **2023 a 2026**

    ---

    O exercício de 2026 é parcial (coleta em 16 e 17/11/2026)

</div>

## Arquitetura

[![Arquitetura do pipeline](img/arquitetura.jpg)](img/arquitetura.jpg)

*Clique na imagem para abrir em tamanho original. O fluxo, as decisões e as tecnologias estão em
[Arquitetura](arquitetura.md).*

## Navegue pela documentação

<div class="grid cards duas" markdown>

-   :material-database-search:{ .lg .middle } __Dados de origem__

    ---

    De onde vêm os dados, como foram coletados e tratados, o modelo de 15 tabelas e a carga no Neon.

    [:octicons-arrow-right-24: Fontes e inventário](fontes.md) ·
    [Coleta](coleta-amrec.md) ·
    [Modelo de dados](modelo.md) ·
    [Banco de origem](banco.md) ·
    [Validação](validacao.md)

-   :material-pipe:{ .lg .middle } __Pipeline__

    ---

    Recursos no Azure, camadas do lake, a DAG do Airflow, os testes e as evidências de cada camada.

    [:octicons-arrow-right-24: Azure e Airflow](azure.md)

-   :material-star-four-points:{ .lg .middle } __Camada Gold__

    ---

    Modelo dimensional em estrela, dimensões com SCD tipo 2, regras de negócio e fórmulas dos indicadores.

    [:octicons-arrow-right-24: Camada Gold](gold.md)

-   :material-chart-bar:{ .lg .middle } __Dashboard__

    ---

    Relatório no Power BI lendo a Gold direto do lake: quatro KPIs e dois gráficos em uma página.

    [:octicons-arrow-right-24: Dashboard](dashboard.md)

</div>

## Onde está cada etapa no repositório

| Etapa | Documentação | Código |
| --- | --- | --- |
| Coleta | [Coleta](coleta-amrec.md) · [Fontes e inventário](fontes.md) | `notebooks/coleta.ipynb` |
| Tratamento | [Modelo de dados](modelo.md) | `notebooks/tratamento.ipynb` |
| Carga e validação do banco | [Banco de origem](banco.md) · [Validação](validacao.md) | `sql/origem.sql` · `sql/carga.sql` · `sql/validacao.sql` |
| Pipeline (Landing, Bronze, Silver e Gold) | [Azure e Airflow](azure.md) | `pipeline/` · `dags/` · `compose.pipeline.yml` |
| Modelo dimensional e indicadores | [Camada Gold](gold.md) | `pipeline/06_gold_dimensoes.py` · `pipeline/07_gold_fatos.py` |
| Dashboard | [Dashboard](dashboard.md) | `Power BI/` |

!!! info "Como rodar"

    A instalação, a execução do pipeline e a publicação desta documentação estão no
    [README do repositório](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados#readme).
