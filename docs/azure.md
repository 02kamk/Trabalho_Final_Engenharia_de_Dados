# Pipeline no Azure com Airflow

> Issues [#59](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/59),
> [#60](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/60) e
> [#61](https://github.com/02kamk/Trabalho_Final_Engenharia_de_Dados/issues/61) (Milestone 8: Infraestrutura na Azure).

O data lake fica no **Azure Data Lake Storage Gen2**, e o **Airflow** e o **Spark** rodam em Docker na VM do grupo
(Ubuntu no WSL). Cada camada é um script Python em `pipeline/`: a Milestone 8 entregou a infraestrutura e a
ingestão na **Landing**, e as Milestones 9 e 10, a Bronze, a Silver e a Gold. A arquitetura completa está em
[Arquitetura](arquitetura.md).

```text
Neon (origem)  →  VM: Airflow + Spark (Docker)  →  Azure Data Lake Storage Gen2
                  orquestra e processa             container datalake-amrec:
                                                   landing/ bronze/ silver/ gold/ controle/ referencia/
```

## Recursos no Azure

| Recurso | Nome | Configuração |
| --- | --- | --- |
| Grupo de recursos | `rg-amrec` | Brazil South |
| Conta de armazenamento | `amreclakekm` | Standard, LRS, **namespace hierárquico habilitado** (Data Lake Storage Gen2) |
| Container | `datalake-amrec` | Privado |
| Orçamento | alerta mensal | Aviso por e-mail ao atingir 80% |

O namespace hierárquico é o que transforma o armazenamento em Data Lake Storage Gen2, com pastas de verdade, que o
Delta Lake precisa. Ele só pode ser escolhido na criação da conta.

O Spark acessa o lake pelo endereço `abfss://datalake-amrec@amreclakekm.dfs.core.windows.net/<camada>/<tabela>`,
autenticado com a chave de acesso da conta.

## Camadas e pastas no lake

| Pasta | Conteúdo | Situação |
| --- | --- | --- |
| `landing/<tabela>/run_id=<execução>/` | CSV bruto exportado do Neon (`pipeline/03_landing.py`) | ✅ Implementada |
| `controle/controle_landing` | Watermark de cada tabela e linhas de cada execução | ✅ Implementada |
| `bronze/<tabela>` | Delta com o CSV da Landing em texto e colunas de controle (`pipeline/04_bronze.py`) | ✅ Executada no Azure (27/11) |
| `controle/controle_bronze` | Execuções da Landing já processadas pela Bronze | ✅ |
| `silver/<tabela>` | Delta tipado, limpo, sem duplicatas, com MERGE pela chave (`pipeline/05_silver.py`) | ✅ Executada no Azure (27/11) |
| `controle/controle_silver` | Execuções da Landing já aplicadas na Silver | ✅ |
| `gold/<tabela>` | Modelo estrela: dimensões com SCD tipo 2, `fato_empenho` e tabelas `agg_` (`pipeline/06_gold_dimensoes.py` e `07_gold_fatos.py`) | ✅ Executada no Azure (27/11) |
| `controle/controle_gold` | Watermark de cada tabela da Silver lida pela Gold | ✅ |
| `referencia/` | Cópias dos CSVs de `referencia/` do repositório, usadas pela Gold | ✅ |

O modelo da Gold, as regras de negócio e os indicadores estão em [Camada Gold](gold.md).

### Como a Landing funciona

Toda tabela do Neon tem `atualizado_em`. A tabela `controle/controle_landing` guarda o maior valor já carregado de cada
tabela (o *watermark*). Cada execução consulta no Neon só as linhas com `atualizado_em` maior que esse valor; o filtro
roda no próprio Postgres, então só o que mudou é transferido. Tabela sem novidade não gera arquivo. O script lê de
volta cada CSV gravado para conferir a quantidade de linhas e calcular o novo watermark.

## Arquivos

| Arquivo | O que é |
| --- | --- |
| `compose.pipeline.yml` | Sobe o Airflow (modo *standalone*) com o Spark, montando `dags/`, `pipeline/` e `referencia/` |
| `docker/airflow-spark/Dockerfile` | Airflow 3.4 + Java 17 (Eclipse Temurin) + PySpark 3.5.3 + delta-spark 3.2.1 |
| `pipeline/comum.py` | Sessão Spark com Delta e acesso ao Azure, caminhos do lake, leitura do Neon e funções para ler e gravar tabelas Delta no lake (usadas também pelas próximas camadas) |
| `pipeline/00_teste_conexao.py` | Teste de ponta a ponta: lê o Neon, grava, lê e faz MERGE numa tabela Delta em `_teste/` |
| `pipeline/03_landing.py` | Ingestão incremental Neon → Landing |
| `pipeline/04_bronze.py` | Landing → Bronze (Delta, append, só execuções novas) |
| `pipeline/05_silver.py` | Bronze → Silver (tipagem, limpeza, qualidade, deduplicação e MERGE) |
| `pipeline/06_gold_dimensoes.py` | Dimensões da Gold com SCD tipo 2 e a `dim_data` |
| `pipeline/07_gold_fatos.py` | `fato_empenho` incremental e as tabelas `agg_` usadas pelo dashboard |
| `pipeline/08_testes_gold.py` | Testes da Gold, só leitura (ver [Testes da Gold](#testes-da-gold)) |
| `dags/amrec_pipeline.py` | A DAG do pipeline, da `landing` aos testes da Gold |

Os pacotes Java do Spark (Delta, `hadoop-azure` e o driver do PostgreSQL) são baixados do Maven Central na primeira
execução e ficam guardados no volume `spark-ivy`.

O Java vem da imagem oficial Eclipse Temurin, e não do `apt` do Debian: na montagem da imagem, os downloads do `apt`
falharam várias vezes com *Hash Sum mismatch*, e o Temurin já traz os certificados que o Java usa para baixar os
pacotes do Spark por HTTPS.

## Credenciais

Ficam em dois arquivos na raiz do repositório, **fora do Git** (os dois estão no `.gitignore`):

| Arquivo | Variáveis |
| --- | --- |
| `.env` | `AZURE_STORAGE_ACCOUNT`, `AZURE_STORAGE_KEY`, `AZURE_CONTAINER` (modelo em `.env.example`) |
| `.env.neon` | `DATABASE_URL_UNPOOLED` (ver [Banco de origem](banco.md)) |

A chave do Azure fica em **amreclakekm → Segurança + rede → Chaves de acesso**. Se ela for exposta (num print, num
commit ou numa mensagem), gire a chave nessa mesma tela e atualize o `.env`.

## Como rodar

No Ubuntu (WSL), na raiz do repositório:

```bash
cd "/mnt/c/.../Trabalho_Final_Engenharia_de_Dados"

# 1. Montar a imagem e ligar o Airflow (a primeira vez leva alguns minutos)
docker compose -f compose.pipeline.yml up -d --build

# 2. Testar Neon → Spark → Delta → Azure
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/00_teste_conexao.py
```

O teste tem que terminar com `OK: Neon, Spark, Delta e Azure Data Lake Storage funcionando juntos.`

Depois de alterar o `.env` ou o `.env.neon`, recrie o contêiner para ele ler os arquivos de novo:
`docker compose -f compose.pipeline.yml up -d --force-recreate`.

Se o teste parar com `JAVA_GATEWAY_EXITED`, o volume `spark-ivy` foi criado com dono `root` e o Spark não consegue
baixar os pacotes. O Dockerfile já cria a pasta com o dono certo, mas um volume criado antes dessa correção continua com
o dono antigo. Para corrigir sem apagar nada:
`docker compose -f compose.pipeline.yml exec -u root airflow chown -R airflow:0 /home/airflow/.ivy2`.

### Airflow

O painel fica em <http://localhost:8080>, com o usuário `admin`. A senha é gerada pelo próprio Airflow:

```bash
docker compose -f compose.pipeline.yml exec airflow cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

A DAG `amrec_pipeline` roda os scripts do `03` ao `08`, um por tarefa, na ordem da lista `ETAPAS` do arquivo
`dags/amrec_pipeline.py`:

```text
landing → bronze → silver → gold_dimensoes → gold_fatos → testes_gold
```

![DAG amrec_pipeline no Airflow, com as 6 tarefas](img/azure/airflow_dag.png)

| Configuração | Valor | Motivo |
| --- | --- | --- |
| Agendamento | Todo dia às 06:00 (America/Sao_Paulo) | A origem muda pouco, e a carga incremental lê só o que mudou |
| Execuções simultâneas | 1 | Duas execuções juntas leriam e gravariam os mesmos watermarks |
| Novas tentativas | Nenhuma | Uma falha indica um problema a corrigir. Depois de corrigir, basta rodar de novo: cada camada só grava o controle depois da carga, e a Silver e a Gold usam MERGE |

Para rodar manualmente, ligue a chave da `amrec_pipeline` e clique em **▶ Trigger**. O agendamento só funciona
enquanto o contêiner estiver ligado.

A primeira execução traz o Neon inteiro (3,4 milhões de linhas, cerca de 0,5 GB da cota mensal de transferência do
Neon). As seguintes leem só as linhas com `atualizado_em` maior que o watermark de cada tabela.

## Validação

- **Teste de conexão (25/11/2026):** `00_teste_conexao.py` leu os 12 municípios do Neon, gravou a tabela Delta em
  `_teste/municipio` no Azure, fez um MERGE e terminou com `OK`.
- **Primeira carga da Landing pela DAG (25/11/2026):** **3.447.345 linhas** nas 15 tabelas, conferidas pela soma de
  `controle/controle_landing`. O total é igual ao do [`docs/validacao.md`](validacao.md), tabela por tabela. A tarefa
  foi interrompida uma vez (o contêiner foi recriado no meio da carga) e retomada pelo Airflow: as tabelas já
  gravadas não foram repetidas, porque cada uma só entra no controle depois de conferida.
- **Reexecução sem mudanças na origem:** 0 linhas gravadas (carga incremental).
- **Primeira carga da Bronze (27/11/2026):** **3.447.345 linhas** nas 15 tabelas, iguais à Landing. A Landing tinha
  dois `run_id`, porque a carga de 25/11 foi interrompida e retomada; a Bronze juntou as duas execuções sem perder nem
  duplicar linhas, e registrou cada uma em `controle/controle_bronze`. Levou cerca de 6 minutos.

  ![Primeira carga da Bronze no Azure](img/azure/bronze_azure.png)

- **Silver (27/11/2026):** nas 15 tabelas, `linhas` é igual a `chaves_distintas`, ou seja, uma linha por chave. Na
  primeira execução, 13 tabelas foram gravadas e a `diaria` falhou: alguns registros têm o ano digitado errado na origem
  (como `0024`), e o Spark, por padrão, não grava em Parquet datas anteriores a 1582. Depois de acrescentar
  `spark.sql.parquet.datetimeRebaseModeInWrite` e `InRead` = `CORRECTED` no `pipeline/comum.py`, a nova execução gravou
  só a `diaria` e a `pagamento_extraorcamentario`, sem refazer as 13 que já estavam no controle.

  ![Silver no Azure: linhas iguais às chaves distintas](img/azure/silver_azure.png)

- **Reexecução da Silver sem mudanças:** `nada novo na Bronze` nas 15 tabelas e 0 linhas aplicadas.

  ![Reexecução da Silver](img/azure/silver_azure_reexecucao.png)

- **Dimensões da Gold (27/11/2026):** `dim_municipio` com 12 chaves e 12 versões, `dim_funcao` com 28,
  `dim_elemento_despesa` com 50 e `dim_data` com 1.461 dias. O script confere que há uma versão atual por chave, sem
  sobreposição de datas e com `sk` única. Os avisos `WindowExec: No Partition Defined` vêm do `row_number` usado para
  calcular a `sk`; como as dimensões têm no máximo 50 linhas, não pesam.

  ![Dimensões da Gold no Azure](img/azure/gold_dimensoes_azure.png)

- **Fatos da Gold (27/11/2026):** **458.797 empenhos** e **R$ 11.488.211.116,97** de empenhado, conferidos com a Silver
  (ver [Camada Gold](gold.md)). Na reexecução sem mudanças, 0 empenhos recalculados.

  ![Fatos da Gold no Azure](img/azure/gold_fatos_azure.png)

  ![Reexecução dos fatos](img/azure/gold_fatos_azure_reexecucao.png)

- **Lake no portal do Azure:** as pastas `landing`, `bronze`, `silver` e `gold`, mais `controle` e `referencia`. A pasta
  `_teste` é do `00_teste_conexao.py` e não faz parte do pipeline.

  ![Container datalake-amrec no portal do Azure](img/azure/container_azure.png)

### Carga completa pela DAG (02/12/2026)

Ensaio da demonstração: a pipeline inteira rodou do zero pelo Airflow, de uma só vez.

1. **Lake esvaziado:** as pastas `landing`, `bronze`, `silver`, `gold` e `controle` foram apagadas no portal do Azure
   (a `referencia` ficou). Sem controle, a próxima execução trata todas as tabelas como novas.
2. **DAG acionada:** a `amrec_pipeline` rodou as 6 tarefas em sequência, todas com sucesso, em **cerca de 20 minutos**
   no total.

    ![Execução da DAG amrec_pipeline no Airflow durante a carga completa](img/azure/airflow_carga_completa.png)

3. **Landing:** `watermark_anterior` vazio (`NULL`) nas 15 tabelas, ou seja, leitura do Neon inteiro: **3.447.345
   linhas**, o mesmo total da [Validação](validacao.md), em 5 min 50 s.

    ![Log da Landing na carga completa: as 15 tabelas e as linhas lidas](img/azure/landing_carga_completa.png)

4. **Gold:** as 8 tabelas gravadas de novo no Azure, a última às 13:01. A `testes_gold` terminou verde: a tarefa falha se
   qualquer um dos 59 testes falhar.

    ![Pasta gold no Azure depois da carga completa](img/azure/gold_carga_completa.png)

5. **Dashboard:** o Power BI Desktop atualizou a partir da Gold nova. Num computador em que o relatório nunca foi
   aberto, a primeira atualização pede a credencial: escolha **Chave da conta** e informe a chave da conta
   `amreclakekm`. Sem ela, o Power BI não consegue listar as pastas e mostra "Não há tabela Delta válida neste local".


## Bronze: como executar no Azure

O `pipeline/04_bronze.py` implementa a Bronze (issue #13). O resultado da primeira carga está em
[Validação](#validacao).

**Pré-requisitos:** os arquivos `.env` e `.env.neon` preenchidos (ver [Credenciais](#credenciais)) e a Landing já
carregada, ou seja, `controle/controle_landing` com linhas.

```bash
cd "/mnt/c/.../Trabalho_Final_Engenharia_de_Dados"
# 1. Garantir que o contêiner está ligado e com o código atual
docker compose -f compose.pipeline.yml up -d --build

# 2. Se a Landing ainda não foi carregada
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/03_landing.py

# 3. Rodar a Bronze
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/04_bronze.py
```

Também dá para acionar a DAG `amrec_pipeline` no Airflow: a tarefa `bronze` roda depois da `landing`.

**Como conferir o resultado**

1. No fim do log, a tabela `controle_bronze` lista uma linha por tabela e execução da Landing.
2. O total de linhas da Bronze deve ser igual à soma de `linhas` em `controle/controle_landing` (3.447.345 na primeira carga).
3. No portal do Azure, em **amreclakekm → Contêineres → datalake-amrec**, devem existir as pastas `bronze/<tabela>` (15) e
   `controle/controle_bronze`, cada uma com uma subpasta `_delta_log`.
4. Uma segunda execução, sem nada novo na Landing, deve imprimir `nada novo na Landing` em todas as tabelas.

**Se algo falhar:** o controle só é gravado depois da conferência de linhas, então basta corrigir e rodar de novo. Se a
execução tiver gravado parte da Bronze antes de falhar, o script apaga as linhas daquele `run_id` antes de gravar outra vez,
e nada fica duplicado.

## Silver: como executar no Azure

O `pipeline/05_silver.py` implementa a Silver (issue #14), com as regras de tipagem, limpeza,
conferência de qualidade, deduplicação por `atualizado_em` e MERGE pela chave primária.

**Pré-requisito:** a Bronze já executada, com `controle/controle_bronze` preenchido.

```bash
# Depois da Bronze (04_bronze.py)
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/05_silver.py
```

**Como conferir o resultado**

1. O log lista, por tabela, as linhas lidas e aplicadas, e termina com uma tabela de linhas e chaves distintas.
2. Em toda tabela da Silver, `linhas` deve ser igual a `chaves_distintas` (uma linha por chave).
3. No portal do Azure devem existir 15 pastas em `silver/<tabela>` e `controle/controle_silver`, cada uma com `_delta_log`.
4. Uma segunda execução, sem nada novo na Bronze, deve imprimir `nada novo na Bronze` em todas as tabelas.

**Se uma conferência de qualidade falhar** (valor que não converte para o tipo ou chave nula), a execução para com a tabela e a
coluna no erro e nada é gravado para ela. Corrija a causa e rode de novo: o controle só é gravado depois do MERGE, e o MERGE
não duplica linhas.

## Testes da Gold

O `pipeline/08_testes_gold.py` tem os testes da Gold (issue #55) e roda como última tarefa da DAG
(`testes_gold`), depois da `gold_fatos`. Ele só lê o lake, e cada teste conta as linhas com problema:

| Situação | Quando |
| --- | --- |
| `OK` | Nenhuma linha com problema |
| `FALHOU` | Erro no pipeline ou na Gold. No fim, o script para com erro e a tarefa fica vermelha no Airflow |
| `AVISO` | Característica dos dados, e não erro do pipeline. Aparece no resultado, mas não para a execução |

| Grupo | O que confere |
| --- | --- |
| Pipeline | Toda execução da Landing chegou à Bronze e à Silver (tabelas de `controle/`); o watermark do `controle_gold` alcançou o último `_processado_silver_em`; as 5 tabelas da Silver lidas pela Gold têm uma linha por chave |
| Estrutura | As 8 tabelas da Gold existem com as colunas do modelo |
| Dimensões | `sk` única (aqui ela é calculada no `06`, e não mais pela coluna de identidade); uma versão atual por chave; versões contínuas de 1900-01-01 a 9999-12-31; versão atual igual à Silver; 12 municípios; membro `-1`; áreas e grupos válidos; `dim_data` com os 1.461 dias |
| Fato | Um registro por empenho; mesmos empenhos, valores e anulações da Silver; empenhado = original − anulado; colunas obrigatórias preenchidas; cada `sk` aponta para a versão da dimensão válida na data de emissão |
| População | Uma população por município e ano, de 2023 a 2026 |
| Agregados | As tabelas `agg_` têm a mesma quantidade e o mesmo empenhado que o fato em cada município e ano; os grupos e as áreas somam o total |
| Indicadores | Os 4 indicadores calculados pela `agg_empenhado_municipio_ano` e direto pelo fato dão o mesmo valor em todos os anos |

Os dois avisos são o empenho com anulações maiores que o valor original (empenhado negativo) e o empenho do Atende.net com
função ou anulação, o que contrariaria as regras de negócio da [Camada Gold](gold.md#regras-de-negocio).

**Como executar:** pela DAG, na tarefa `testes_gold`, ou direto no contêiner:

```bash
docker compose -f compose.pipeline.yml exec airflow python /opt/airflow/pipeline/08_testes_gold.py
```

O fim do log mostra os 4 indicadores de cada ano, a tabela com todos os testes e o resumo
(`59 testes: X OK, Y falharam, Z aviso(s)`).

**Resultado no Azure (28/11/2026):** com a Gold carregada pelo `06` e pelo `07` em 27/11, **59 testes, 58 OK, 0 falharam e 1
aviso**. O aviso é o empenho com anulações maiores que o valor original, que já vem assim do
portal.

![Resultado do 08_testes_gold no Azure](img/azure/testes_gold_azure.png)

### Teste com UPDATE no Neon (SCD tipo 2 e carga incremental)

Em 28/11/2026, a data de coleta de Treviso foi alterada na origem e o pipeline rodou do `03` ao `08`:

```sql
UPDATE origem.municipio SET data_coleta = current_date WHERE ibge = '4218350';
```

A Landing leu só a linha alterada (`municipio`, 1 linha), e a `dim_municipio` passou a ter duas versões de Treviso
(horários em UTC):

| `sk_municipio` | `data_coleta` | `data_inicio` | `data_fim` | `registro_atual` |
| --- | --- | --- | --- | --- |
| 10 | 2026-11-24 | 1900-01-01 00:00 | 2026-11-28 22:54 | falso |
| 13 | 2026-11-28 | 2026-11-28 22:54 | 9999-12-31 00:00 | verdadeiro |

A versão antiga foi fechada no momento da alteração na origem, e a nova vale a partir dele. Os testes da Gold rodaram
no fim e passaram: 59 testes, 58 OK, 0 falharam e 1 aviso. Esse é o mesmo roteiro da demonstração da carga incremental
(issue #68).

Para conferir as versões de um município no lake:

```bash
docker compose -f compose.pipeline.yml exec airflow python -c "import sys; sys.path.insert(0, '/opt/airflow/pipeline'); from comum import criar_spark, ler, mostrar; s = criar_spark('consulta'); mostrar(ler(s, 'gold', 'dim_municipio').where(\"ibge = '4218350'\").orderBy('data_inicio'))"
```
