# Arquitetura

> Issue [#25](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/25).

[![Arquitetura do pipeline](img/arquitetura.jpg)](img/arquitetura.jpg)

*Clique na imagem para abrir em tamanho original.*

O projeto tem duas partes. A primeira roda uma vez: os notebooks coletam as despesas nos portais de transparência,
tratam os dados e geram os CSVs que são carregados no banco de origem, no Neon. A segunda é o pipeline, que roda todo
dia: o Airflow aciona os scripts do Spark, que levam do Neon para o data lake no Azure só o que mudou, camada por
camada, até a Gold que o Power BI lê.

## Fluxo

| Etapa | Onde roda | Entrada | Saída | Código |
| --- | --- | --- | --- | --- |
| Coleta | Máquina de quem roda o notebook | Portais Betha (10 municípios) e Atende.net (2) | Arquivos brutos em `dados/brutos/` | `notebooks/coleta.ipynb` |
| Tratamento | Máquina de quem roda o notebook | Arquivos brutos | 15 CSVs em `dados/tratados/` | `notebooks/tratamento.ipynb` |
| Carga | Neon | CSVs tratados | Esquema `origem`, 15 tabelas em 3FN | `sql/origem.sql`, `sql/carga.sql` |
| Landing | Spark na VM → Azure | Neon, só linhas com `atualizado_em` maior que o watermark | CSV em `landing/<tabela>/run_id=<execução>/` | `pipeline/03_landing.py` |
| Bronze | Spark na VM → Azure | Execuções novas da Landing | Delta em `bronze/<tabela>`, tudo em texto | `pipeline/04_bronze.py` |
| Silver | Spark na VM → Azure | Execuções novas da Bronze | Delta tipado, limpo e sem duplicatas em `silver/<tabela>` | `pipeline/05_silver.py` |
| Gold | Spark na VM → Azure | Silver e `referencia/` | Dimensões SCD tipo 2, `fato_empenho`, `fato_populacao` e tabelas `agg_` em `gold/<tabela>` | `pipeline/06_gold_dimensoes.py`, `pipeline/07_gold_fatos.py` |
| Testes | Spark na VM | Controle, Silver e Gold | 59 testes; a tarefa falha se algum der `FALHOU` | `pipeline/08_testes_gold.py` |
| Dashboard | Power BI Desktop | Tabelas Delta da Gold no Azure | Relatório com os 4 indicadores | `Power BI/` |

As etapas da Landing aos testes são as tarefas da DAG `amrec_pipeline`, nessa ordem. Uma tarefa só começa se a
anterior terminou com sucesso.

## Decisões

**Banco de origem separado do lake.** O Neon faz o papel do sistema transacional: as 15 tabelas em 3FN, com chaves e
`atualizado_em` em todas. O pipeline só lê dele, então o banco pode ser recriado a partir dos CSVs sem mexer no lake.

**Carga incremental em todas as camadas.** Cada camada guarda em `controle/` o que já processou: a Landing guarda o
maior `atualizado_em` de cada tabela, a Bronze e a Silver guardam as execuções da Landing já aplicadas, e a Gold guarda
o maior `_processado_silver_em`. Assim, uma execução sem mudança na origem não grava nada, e uma execução que falhou no
meio pode ser repetida sem duplicar linhas: o controle só é gravado depois da carga, e a Silver e a Gold usam MERGE.

**Delta Lake da Bronze em diante.** O Delta dá MERGE, histórico de versões e leitura consistente mesmo durante uma
gravação. A Landing fica em CSV porque é a cópia bruta do que veio do Neon.

**Modelo estrela na Gold.** As dimensões de município, função e elemento de despesa guardam histórico (SCD tipo 2), e o
fato aponta para a versão válida na data de emissão do empenho. As tabelas `agg_` já trazem os totais por município,
ano, grupo e área, e o dashboard lê essas tabelas em vez de somar o fato inteiro. Os detalhes estão em
[Camada Gold](gold.md).

**Airflow e Spark em Docker na VM.** O pipeline começou num MVP local com MinIO ([MVP local](minio.md)) e passou pelo
Databricks Free Edition ([Lakehouse no Databricks](databricks.md)). Ele saiu do Databricks e foi para o Azure com
Airflow, que orquestra as tarefas com agendamento, e Spark com Delta rodando no mesmo contêiner, em modo local. Os
notebooks do Databricks viraram os scripts de `pipeline/`, com a mesma lógica; a Gold no Azure deu os mesmos números
do Databricks (ver [Validação no Azure](azure.md#validacao)).

**Power BI lendo direto a Gold.** O conector `DeltaLake.Table` lê as tabelas Delta do Azure Data Lake Storage sem
banco intermediário (ver [Dashboard](dashboard.md#conexao-com-a-gold)).

## Tecnologias

| Tecnologia | Versão | Uso |
| --- | --- | --- |
| Python, pandas e Jupyter | Python 3.10 ou superior | Coleta e tratamento |
| PostgreSQL no Neon | 18 | Banco de origem |
| Azure Data Lake Storage Gen2 | | Data lake (conta `amreclakekm`, container `datalake-amrec`) |
| Apache Airflow | 3.4.0 | Orquestração (DAG `amrec_pipeline`) |
| Apache Spark (PySpark) | 3.5.3 | Processamento das camadas |
| Delta Lake (`delta-spark`) | 3.2.1 | Formato das tabelas da Bronze, Silver e Gold |
| Docker e Docker Compose | | Contêiner do Airflow com Java 17 e Spark (`compose.pipeline.yml`) |
| Power BI Desktop | | Dashboard (projeto `.pbip`) |
| MkDocs | 1.6 | Esta documentação |

## Segurança

As credenciais ficam fora do Git, nos arquivos `.env` (chave da conta do Azure) e `.env.neon` (conexão com o Neon),
ambos no `.gitignore`. O container do Azure é privado, e o Power BI acessa o lake com a chave da conta, informada na
hora de atualizar os dados. Os CPFs publicados inteiros são mascarados no tratamento, antes de chegar ao banco.
