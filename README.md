# Despesas públicas da AMREC

Trabalho final de Engenharia de Dados.

## Descrição

O projeto reúne as despesas públicas dos 12 municípios da Associação dos Municípios da Região Carbonífera (AMREC), em Santa Catarina, de 2023 a 2026, e as leva até um dashboard no Power BI, passando por um banco de origem e um data lake em camadas.

![Arquitetura do pipeline](docs/img/arquitetura.jpg)

1. **Coleta:** [notebooks/coleta.ipynb](notebooks/coleta.ipynb) baixa, registro a registro, as despesas dos 10 municípios que publicam no portal Betha e confere os arquivos exportados manualmente do portal Atende.net de Treviso e Morro da Fumaça.
2. **Tratamento:** [notebooks/tratamento.ipynb](notebooks/tratamento.ipynb) une as duas fontes, limpa e padroniza os dados, confere chaves e regras de domínio e gera um CSV por tabela.
3. **Banco de origem:** os scripts em [sql/](sql) criam o esquema `origem` no [Neon](https://neon.com) (PostgreSQL), carregam os CSVs e validam o resultado. São 15 tabelas em 3FN e 3,45 milhões de linhas.
4. **Pipeline:** o Airflow, em Docker, roda todo dia os scripts de [pipeline/](pipeline), que usam Spark com Delta Lake para levar ao Azure Data Lake Storage só o que mudou no Neon, camada por camada: Landing (CSV), Bronze, Silver e Gold (Delta). A Gold é um modelo estrela com dimensões SCD tipo 2, e a última tarefa roda 59 testes sobre ela.
5. **Dashboard:** o relatório em [Power BI/](Power%20BI) lê as tabelas da Gold direto do Azure e mostra os 4 indicadores do projeto.

Antes do Azure, o pipeline passou por um MVP local com MinIO e pelo Databricks Free Edition. Os dois ficam como registro em [MVP local](docs/minio.md) e [Lakehouse no Databricks](docs/databricks.md).

| Pasta ou arquivo | Conteúdo |
| --- | --- |
| [notebooks/](notebooks) | Coleta (`coleta.ipynb`) e tratamento (`tratamento.ipynb`) |
| [sql/](sql) | DDL do esquema `origem`, carga dos CSVs e validação |
| [pipeline/](pipeline) | Scripts do pipeline: `03_landing.py` a `07_gold_fatos.py`, testes da Gold (`08_testes_gold.py`) e funções comuns (`comum.py`) |
| [dags/amrec_pipeline.py](dags/amrec_pipeline.py) | DAG do Airflow, da Landing aos testes da Gold |
| [compose.pipeline.yml](compose.pipeline.yml) | Airflow com Spark em Docker |
| [docker/airflow-spark/](docker/airflow-spark) | Imagem do Airflow com Java 17, PySpark e Delta Lake |
| [databricks/](databricks) | Notebooks da versão no Databricks e os arquivos de referência usados pela Gold (`referencia/`) |
| [scripts/elemento_grupo.py](scripts/elemento_grupo.py) | Gera o `elemento_grupo.csv` (grupo de despesa de cada elemento) |
| [Power BI/](Power%20BI) | Dashboard, salvo como projeto `.pbip` |
| [compose.airflow.yml](compose.airflow.yml) | MVP local com MinIO (substituído) |
| [.env.example](.env.example) | Modelo do `.env` com as variáveis do Azure |
| [docs/](docs) | Documentação em MkDocs |

## Avisos

- **O exercício de 2026 é parcial.** Ele cobre os dados publicados até a coleta de 16 e 17/11/2026.
- **Os dados não ficam no Git.** Os brutos contêm CPF e CNPJ, e os tratados (~400 MB) passam do limite de arquivo do GitHub. A pasta `dados/` inteira está no `.gitignore`, e os notebooks reproduzem tudo.
- **Dados pessoais.** CPF nunca é gravado completo: o tratamento mascara no padrão `***XXXXXX**` os CPFs publicados inteiros, inclusive dentro de textos livres.
- **O `sql/origem.sql` apaga e recria o esquema `origem`.** O banco é inteiramente reproduzido a partir dos CSVs; não guarde nada no esquema que não venha da carga.
- **Limites do plano gratuito do Neon:** 1 GB de armazenamento (a base ocupa 771 MB) e 5 GB de transferência por mês. A primeira execução do pipeline transfere a base inteira, cerca de 0,5 GB; as seguintes, só o que mudou. Veja [Banco de origem](docs/banco.md#limites-do-plano-gratuito-do-neon).
- **Credenciais.** A chave da conta do Azure fica no `.env` e a conexão com o Neon no `.env.neon`, os dois fora do Git. Não commite esses arquivos nem mostre as chaves em prints. Se uma chave vazar, gire-a no portal (Azure: **amreclakekm → Segurança + rede → Chaves de acesso**; Neon: redefinir a senha do usuário) e atualize o arquivo.
- **Custo no Azure.** A conta de armazenamento tem um alerta de orçamento mensal. O Spark roda na VM do grupo, então o Azure cobra só o armazenamento e as operações no lake.

## Pré-requisitos

| Ferramenta | Uso |
| --- | --- |
| Python 3.10 ou superior, com `pandas` e Jupyter | Coleta e tratamento |
| Cliente `psql` (PostgreSQL Command Line Tools) | Aplicar o DDL, carregar e validar os dados |
| Acesso ao projeto Neon `aged-dawn-21484247` | Banco de origem (PostgreSQL 18) |
| Docker com Docker Compose | Rodar o Airflow e o Spark do pipeline. No Windows, pelo Ubuntu no WSL |
| Chave de acesso da conta `amreclakekm` no Azure | Gravar e ler o data lake |
| Power BI Desktop (Windows) | Abrir o dashboard |
| MkDocs 1.6 ([requirements-docs.txt](requirements-docs.txt)) | Gerar a documentação |

As versões do Airflow (3.4.0), do PySpark (3.5.3) e do Delta Lake (3.2.1) ficam fixadas no [Dockerfile](docker/airflow-spark/Dockerfile) e não precisam ser instaladas na máquina.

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

## Como usar

### Coletar, tratar e carregar o banco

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

### Rodar o pipeline

O painel do Airflow fica em <http://localhost:8080>, com o usuário `admin`. A senha é gerada pelo próprio Airflow:

```bash
docker compose -f compose.pipeline.yml exec airflow cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

A DAG `amrec_pipeline` roda todo dia às 06:00 enquanto o contêiner estiver ligado. Para rodar na hora, ligue a chave da DAG e clique em **▶ Trigger**. As tarefas são:

```text
landing → bronze → silver → gold_dimensoes → gold_fatos → testes_gold
```

![DAG amrec_pipeline no Airflow](docs/img/azure/airflow_dag.png)

Cada script também pode ser rodado sozinho, por exemplo a Silver:

```bash
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/05_silver.py
```

Para ver a carga incremental funcionando, altere uma linha no Neon e rode a DAG de novo: só essa linha passa pelas camadas, e a dimensão guarda a versão antiga e a nova.

```sql
UPDATE origem.municipio SET data_coleta = current_date WHERE ibge = '4218350';
```

O resultado desse teste está em [Teste com UPDATE no Neon](docs/azure.md#teste-com-update-no-neon-scd-tipo-2-e-carga-incremental).

### Abrir o dashboard

Abra `Power BI/dashboard_amrec.pbip` no Power BI Desktop e clique em **Atualizar**. Na primeira vez, escolha **Chave da conta** e informe a chave da conta `amreclakekm`. O passo a passo está em [Dashboard](docs/dashboard.md#como-abrir).

![Dashboard, ano de 2025](docs/img/dashboard/visao_geral.png)

### Consultar o banco de origem

Exemplo: quantidade de empenhos por município e exercício.

```bash
psql --dbname="$DATABASE_URL" -X -c "SELECT m.nome, e.ano, count(*) FROM origem.empenho e JOIN origem.municipio m USING (ibge) GROUP BY 1, 2 ORDER BY 1, 2;"
```

## Testes

A integridade dos dados é conferida em três pontos.

**No tratamento.** O notebook só exporta os CSVs se todas as conferências passarem: chaves primárias e únicas sem repetição, nenhuma das 18 chaves estrangeiras com órfãos, regras de domínio, nenhum CPF completo e o critério de 80% das tabelas com 10 mil linhas ou mais.

**Depois da carga do banco.** O [sql/validacao.sql](sql/validacao.sql) só faz leitura e mostra as linhas por tabela, as restrições do catálogo, os empenhos por município e exercício, CPFs completos (o esperado é 0) e o tamanho do esquema:

```bash
psql --dbname="$DATABASE_URL" -X -v ON_ERROR_STOP=1 -f sql/validacao.sql
```

O resultado da carga de 17/11/2026 está em [Validação](docs/validacao.md).

**No pipeline.** O [pipeline/08_testes_gold.py](pipeline/08_testes_gold.py) roda 59 testes sobre o lake, só com leitura: controle das cargas, estrutura das tabelas, versões das dimensões SCD tipo 2, fato igual à Silver, tabelas agregadas e os 4 indicadores. Ele é a última tarefa da DAG e falha se algum teste falhar. Para rodar sozinho:

```bash
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/08_testes_gold.py
```

O fim do log mostra o resumo, por exemplo `59 testes: 58 OK, 0 falharam, 1 aviso(s)`. O que cada teste confere está em [Testes da Gold](docs/azure.md#testes-da-gold).

## Documentação

A documentação completa está publicada em <https://02kamk.github.io/Trabalho_Final_Engenharia_de_Dados/> e começa em [docs/index.md](docs/index.md):

- [Arquitetura](docs/arquitetura.md): fluxo, decisões e tecnologias.
- [Coleta da AMREC](docs/coleta-amrec.md): por que a base mudou, fontes avaliadas, coleta e defeitos encontrados nos arquivos.
- [Fontes e inventário](docs/fontes.md): consultas usadas e descartadas, colunas, granularidade e chaves.
- [Modelo de dados](docs/modelo.md): as 15 tabelas, colunas, chaves e decisões de normalização.
- [Banco de origem](docs/banco.md): Neon, carga e limites do plano gratuito.
- [Pipeline no Azure com Airflow](docs/azure.md): recursos no Azure, camadas, DAG, execução e evidências.
- [Camada Gold](docs/gold.md): modelo dimensional, regras de negócio e indicadores.
- [Dashboard](docs/dashboard.md): conexão com a Gold, modelo semântico e gráficos.
- [Validação](docs/validacao.md): contagens, conferências e registros descartados.
- [Lakehouse no Databricks](docs/databricks.md) e [MVP local](docs/minio.md): versões anteriores do pipeline.

Para ver a documentação na máquina:

```bash
python -m mkdocs serve
```

Ela fica em <http://127.0.0.1:8000>. Para publicar uma nova versão no GitHub Pages:

```bash
python -m mkdocs gh-deploy
```

## Integrantes

| Nome | GitHub |
| --- | --- |
| Eric Garcia | [@engericgarcia](https://github.com/engericgarcia) |
| Isabelle Feltrin | [@isabellefeltrin](https://github.com/isabellefeltrin) |
| Kamily Hilario | [@02kamk](https://github.com/02kamk) |
| Kauã Lucas | [@kaualucs](https://github.com/kaualucs) |
| Raffael Michels | [@raffamichels](https://github.com/raffamichels) |
