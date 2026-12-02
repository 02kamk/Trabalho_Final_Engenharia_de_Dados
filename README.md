# Despesas públicas da AMREC

[![Docs](https://img.shields.io/badge/docs-mkdocs--material-blue)](https://02kamk.github.io/Trabalho_Final_Engenharia_de_Dados/)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Airflow](https://img.shields.io/badge/Airflow-3.4-017CEE?logo=apacheairflow&logoColor=white)
![Spark](https://img.shields.io/badge/Spark-3.5.3-E25A1C?logo=apachespark&logoColor=white)
![Delta Lake](https://img.shields.io/badge/Delta%20Lake-3.2.1-00ADD4)
![Azure](https://img.shields.io/badge/Azure-Data%20Lake%20Gen2-0078D4?logo=microsoftazure&logoColor=white)
![Power BI](https://img.shields.io/badge/Power%20BI-dashboard-F2C811?logo=powerbi&logoColor=black)

Trabalho final da disciplina de Engenharia de Dados do curso de Engenharia de Software da UNISATC.

O projeto reúne as despesas públicas dos 12 municípios da Associação dos Municípios da Região Carbonífera (AMREC), em Santa Catarina, de 2023 a 2026. Os dados são coletados nos portais de transparência, carregados num banco PostgreSQL no [Neon](https://neon.com) (15 tabelas em 3FN, 3,45 milhões de linhas) e levados por um pipeline com Airflow e Spark até um data lake em camadas no Azure Data Lake Storage (Landing, Bronze, Silver e Gold, com Delta Lake). A Gold alimenta um dashboard no Power BI.

A documentação completa está publicada em **<https://02kamk.github.io/Trabalho_Final_Engenharia_de_Dados/>**.

## Desenho de Arquitetura

![Arquitetura do pipeline](docs/img/arquitetura.jpg)

O fluxo, as decisões e as tecnologias estão em [Arquitetura](docs/arquitetura.md). O arquivo editável do diagrama é o [docs/arquitetura.drawio](docs/arquitetura.drawio).

## Pré-requisitos e ferramentas utilizadas

| Ferramenta | Uso |
| --- | --- |
| Python 3.10 ou superior, com `pandas` e Jupyter | Coleta e tratamento |
| Cliente `psql` (PostgreSQL Command Line Tools) | Aplicar o DDL, carregar e validar os dados |
| PostgreSQL 18 no Neon (projeto `aged-dawn-21484247`) | Banco de origem |
| Docker com Docker Compose | Rodar o Airflow e o Spark do pipeline. No Windows, pelo Ubuntu no WSL |
| Apache Airflow 3.4.0 | Orquestração (DAG `amrec_pipeline`) |
| Apache Spark 3.5.3 e Delta Lake 3.2.1 | Processamento das camadas e formato das tabelas |
| Azure Data Lake Storage Gen2 (conta `amreclakekm`) | Data lake |
| Power BI Desktop (Windows) | Dashboard |
| MkDocs com Material for MkDocs ([requirements-docs.txt](requirements-docs.txt)) | Documentação |

As versões do Airflow, do PySpark e do Delta Lake ficam fixadas no [Dockerfile](docker/airflow-spark/Dockerfile) e não precisam ser instaladas na máquina.

### Avisos

> [!IMPORTANT]
> - **O exercício de 2026 é parcial.** Ele cobre os dados publicados até a coleta de 16 e 17/11/2026.
> - **Os dados não ficam no Git.** Os brutos contêm CPF e CNPJ, e os tratados (~400 MB) passam do limite de arquivo do GitHub. A pasta `dados/` inteira está no `.gitignore`, e os notebooks reproduzem tudo.
> - **Dados pessoais.** CPF nunca é gravado completo: o tratamento mascara no padrão `***XXXXXX**` os CPFs publicados inteiros, inclusive dentro de textos livres.
> - **O `sql/origem.sql` apaga e recria o esquema `origem`.** O banco é inteiramente reproduzido a partir dos CSVs; não guarde nada no esquema que não venha da carga.
> - **Limites do plano gratuito do Neon:** 1 GB de armazenamento (a base ocupa 771 MB) e 5 GB de transferência por mês. A primeira execução do pipeline transfere a base inteira, cerca de 0,5 GB; as seguintes, só o que mudou. Veja [Banco de origem](docs/banco.md#limites-do-plano-gratuito-do-neon).
> - **Credenciais.** A chave da conta do Azure fica no `.env` e a conexão com o Neon no `.env.neon`, os dois fora do Git. Não commite esses arquivos nem mostre as chaves em prints. Se uma chave vazar, gire-a no portal (Azure: **amreclakekm → Segurança + rede → Chaves de acesso**; Neon: redefinir a senha do usuário) e atualize o arquivo.

## Instalação

1. Clone o repositório:

    ```bash
    git clone https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados.git
    cd Trabalho_Final_Engenharia_de_Dados
    ```

2. Para os notebooks e a documentação, crie um ambiente virtual e instale as dependências:

    ```bash
    python -m venv .venv
    source .venv/bin/activate          # no PowerShell: .\.venv\Scripts\Activate.ps1
    python -m pip install pandas jupyter -r requirements-docs.txt
    ```

3. Crie o `.env.neon` com a conexão do banco. Com acesso à organização no Neon, use a CLI (`npm i -g neon`):

    ```bash
    neon login
    neon link --project-id aged-dawn-21484247 --no-env-pull -y
    neon env pull --file .env.neon
    ```

    Sem a CLI, peça a string de conexão ao responsável pelo projeto e grave-a em `.env.neon` como `DATABASE_URL_UNPOOLED=...`. Os detalhes estão em [Banco de origem](docs/banco.md).

4. Crie o `.env` a partir do modelo e preencha `AZURE_STORAGE_KEY` com a chave da conta:

    ```bash
    cp .env.example .env
    ```

5. Monte a imagem e ligue o Airflow (a primeira vez leva alguns minutos):

    ```bash
    docker compose -f compose.pipeline.yml up -d --build
    ```

6. Teste a ligação entre Neon, Spark, Delta e Azure:

    ```bash
    docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/00_teste_conexao.py
    ```

    O teste tem que terminar com `OK: Neon, Spark, Delta e Azure Data Lake Storage funcionando juntos.` Se parar com `JAVA_GATEWAY_EXITED`, veja [Como rodar](docs/azure.md#como-rodar).

Depois de alterar o `.env`, o `.env.neon` ou o `compose.pipeline.yml`, recrie o contêiner: `docker compose -f compose.pipeline.yml up -d --force-recreate`.

## Como usar

### 1. Coletar, tratar e carregar o banco

Esta parte roda uma vez. Rode os dois notebooks em ordem, do início ao fim (**Restart & Run All**):

1. `notebooks/coleta.ipynb`: leva algumas horas na primeira vez, porque o portal Betha entrega poucos registros por segundo. É retomável: se for interrompido, rode de novo e só o que falta é baixado. Os CSVs de Treviso e Morro da Fumaça são exportados à mão; as instruções estão no próprio notebook.
2. `notebooks/tratamento.ipynb`: gera os 15 CSVs em `dados/tratados/` em poucos minutos.

Depois aplique o DDL e a carga. Os dois scripts rodam em uma única transação: se algo falhar, nada é gravado.

```bash
export DATABASE_URL="$(grep '^DATABASE_URL_UNPOOLED=' .env.neon | cut -d= -f2- | tr -d '"')"
psql --dbname="$DATABASE_URL" -X -v ON_ERROR_STOP=1 -f sql/origem.sql
psql --dbname="$DATABASE_URL" -X -v ON_ERROR_STOP=1 -f sql/carga.sql
```

No Windows, os comandos para PowerShell estão em [Banco de origem](docs/banco.md).

### 2. Orquestrar o pipeline no Airflow

O painel do Airflow fica em <http://localhost:8080>, com o usuário `admin`. A senha é gerada pelo próprio Airflow:

```bash
docker compose -f compose.pipeline.yml exec airflow cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

A DAG `amrec_pipeline` ([dags/amrec_pipeline.py](dags/amrec_pipeline.py)) roda um script de [pipeline/](pipeline) por tarefa, nesta ordem. Uma tarefa só começa se a anterior terminou com sucesso:

| Tarefa | Script | O que faz |
| --- | --- | --- |
| `landing` | `03_landing.py` | Lê do Neon só as linhas novas ou alteradas e grava CSV na Landing |
| `bronze` | `04_bronze.py` | Grava em Delta as execuções novas da Landing |
| `silver` | `05_silver.py` | Tipa, limpa, deduplica e faz MERGE pela chave |
| `gold_dimensoes` | `06_gold_dimensoes.py` | Dimensões com SCD tipo 2 e `dim_data` |
| `gold_fatos` | `07_gold_fatos.py` | `fato_empenho` incremental e as tabelas `agg_` do dashboard |
| `testes_gold` | `08_testes_gold.py` | 59 testes da Gold; a tarefa falha se algum falhar |

| Configuração | Valor |
| --- | --- |
| Agendamento | Todo dia às 06:00 (America/Sao_Paulo), enquanto o contêiner estiver ligado |
| Execuções simultâneas | 1 |
| Novas tentativas | Nenhuma. Depois de corrigir uma falha, basta rodar de novo: nada é duplicado |

Para rodar na hora, ligue a chave da DAG no painel e clique em **▶ Trigger**. Cada script também pode ser rodado sozinho, por exemplo a Silver:

```bash
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/05_silver.py
```

### 3. Ver a carga incremental

Altere uma linha no Neon e rode a DAG de novo: só essa linha passa pelas camadas, e a dimensão guarda a versão antiga e a nova.

```sql
UPDATE origem.municipio SET data_coleta = current_date WHERE ibge = '4218350';
```

Para conferir as versões do município na Gold:

```bash
docker compose -f compose.pipeline.yml exec airflow python -c "import sys; sys.path.insert(0, '/opt/airflow/pipeline'); from comum import criar_spark, ler, mostrar; s = criar_spark('consulta'); mostrar(ler(s, 'gold', 'dim_municipio').where(\"ibge = '4218350'\").orderBy('data_inicio'))"
```

### 4. Abrir o dashboard

Abra `Power BI/dashboard_amrec.pbip` no Power BI Desktop e clique em **Atualizar**. Na primeira vez, escolha **Chave da conta** e informe a chave da conta `amreclakekm`.

## Testes

**No tratamento.** O notebook só exporta os CSVs se todas as conferências passarem: chaves primárias e únicas sem repetição, nenhuma das 18 chaves estrangeiras com órfãos, regras de domínio, nenhum CPF completo e o critério de 80% das tabelas com 10 mil linhas ou mais.

**Depois da carga do banco.** O [sql/validacao.sql](sql/validacao.sql) só faz leitura:

```bash
psql --dbname="$DATABASE_URL" -X -v ON_ERROR_STOP=1 -f sql/validacao.sql
```

**No pipeline.** O [pipeline/08_testes_gold.py](pipeline/08_testes_gold.py) roda 59 testes sobre o lake, só com leitura, e é a última tarefa da DAG. Para rodar sozinho:

```bash
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/08_testes_gold.py
```

O fim do log mostra o resumo, por exemplo `59 testes: 58 OK, 0 falharam, 1 aviso(s)`.

## Documentação (MkDocs)

As páginas ficam em [docs/](docs) e a configuração do site em [mkdocs.yml](mkdocs.yml), com o tema Material for MkDocs. Para ver localmente (com o ambiente virtual do passo 2 da instalação ativado):

```bash
python -m mkdocs serve
```

Acesse o site em <http://127.0.0.1:8000>. Para conferir se o site gera sem erros nem links quebrados:

```bash
python -m mkdocs build --strict
```

Para publicar o site estático no GitHub Pages (branch `gh-pages`), rode na branch `main` atualizada:

```bash
python -m mkdocs gh-deploy
```

| Página | Conteúdo |
| --- | --- |
| [Arquitetura](docs/arquitetura.md) | Diagrama, fluxo, decisões e tecnologias |
| [Fontes e inventário](docs/fontes.md) e [Coleta](docs/coleta-amrec.md) | Fontes, coleta e defeitos encontrados nos arquivos |
| [Modelo de dados](docs/modelo.md) e [Banco de origem](docs/banco.md) | As 15 tabelas e a carga no Neon |
| [Validação](docs/validacao.md) | Contagens e conferências da carga |
| [Azure e Airflow](docs/azure.md) | Recursos no Azure, camadas, DAG, testes e evidências |
| [Camada Gold](docs/gold.md) | Modelo dimensional, regras de negócio e indicadores |
| [Dashboard](docs/dashboard.md) | Conexão com a Gold, indicadores e gráficos |

## Colaboração

1. Abra uma **issue** para discutir a tarefa ou o bug.
2. Crie uma **branch** a partir da `main` atualizada:

    ```bash
    git checkout main
    git pull
    git checkout -b feat/nome-da-tarefa
    ```

3. Faça as alterações e os **commits** seguindo o [Conventional Commits](https://www.conventionalcommits.org/pt-br/v1.0.0/) (`feat:`, `fix:`, `docs:`, `refactor:`).
4. Envie um **pull request** para a `main`, citando a issue (`Closes #25`, por exemplo).
5. Aguarde a revisão de outro integrante e o merge.

## Autores

| Nome | GitHub |
| --- | --- |
| Eric Garcia | [@engericgarcia](https://github.com/engericgarcia) |
| Isabelle Feltrin | [@isabellefeltrin](https://github.com/isabellefeltrin) |
| Kamily Hilario | [@02kamk](https://github.com/02kamk) |
| Kauã Lucas | [@kaualucs](https://github.com/kaualucs) |
| Raffael Michels | [@raffamichels](https://github.com/raffamichels) |

## Referências

**Fontes dos dados**

- Portal da Transparência Betha: <https://transparencia.betha.cloud/>
- Portais da Transparência Atende.net de [Treviso](https://treviso.atende.net/transparencia/grupo/despesas) e [Morro da Fumaça](https://morrodafumaca.atende.net/transparencia/grupo/despesas)
- IBGE, SIDRA, tabela 6579 (estimativas da população): <https://sidra.ibge.gov.br/tabela/6579>
- IBGE, Censo Demográfico 2022 (população de 2023)
- Portaria Interministerial STN/SOF nº 163/2001 (classificação da despesa por natureza: grupos e elementos)
- Portaria MOG nº 42/1999 (classificação funcional: funções e subfunções)

**Ferramentas**

- Apache Airflow: <https://airflow.apache.org/docs/apache-airflow/stable/>
- Apache Spark 3.5.3: <https://spark.apache.org/docs/3.5.3/>
- Delta Lake (MERGE e SCD tipo 2): <https://docs.delta.io/latest/delta-update.html>
- Azure Data Lake Storage Gen2: <https://learn.microsoft.com/azure/storage/blobs/data-lake-storage-introduction>
- Conector ABFS do Hadoop: <https://hadoop.apache.org/docs/r3.3.4/hadoop-azure/abfs.html>
- Docker Compose: <https://docs.docker.com/compose/>
- Neon: <https://neon.com/docs/introduction>
- Power Query, `DeltaLake.Table`: <https://learn.microsoft.com/powerquery-m/deltalake-table>
- MkDocs e Material for MkDocs: <https://www.mkdocs.org/> e <https://squidfunk.github.io/mkdocs-material/>

**Bibliografia**

- KIMBALL, Ralph; ROSS, Margy. *The Data Warehouse Toolkit: The Definitive Guide to Dimensional Modeling*. 3. ed. Indianapolis: Wiley, 2013.

- Repositório modelo da disciplina: <https://github.com/jlsilva01/projeto-ed-satc>
