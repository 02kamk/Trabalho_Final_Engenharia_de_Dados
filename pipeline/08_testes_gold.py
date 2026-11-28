"""Testes da camada Gold no Azure Data Lake Storage.

Adaptação do databricks/08_testes_gold.py (issue #55). Rode depois do 07_gold_fatos.py; na DAG amrec_pipeline é a
última tarefa (testes_gold). Confere se as camadas rodaram até o fim e se a Gold está correta.

O script só lê o lake. Cada teste conta as linhas com problema e vira uma linha no resultado:

| Situação | Quando                                                                |
| -------- | --------------------------------------------------------------------- |
| OK       | Nenhuma linha com problema                                            |
| FALHOU   | Erro no pipeline ou na Gold. No fim, a execução para com erro         |
| AVISO    | Característica dos dados, e não erro do pipeline. Não para a execução |

| Grupo       | O que confere                                                                                    |
| ----------- | ------------------------------------------------------------------------------------------------ |
| Pipeline    | Toda execução da Landing chegou à Bronze e à Silver, e a Gold leu tudo o que a Silver processou  |
| Estrutura   | As 8 tabelas da Gold existem com as colunas do modelo                                            |
| Dimensões   | sk única, uma versão atual por chave, versões contínuas de 1900 a 9999, versão atual = Silver    |
| Fato        | Um registro por empenho, mesmos valores e anulações da Silver, versão certa da dimensão na data |
| População   | Uma população por município e ano, de 2023 a 2026                                                |
| Agregados   | As tabelas agg_ somam o mesmo que o fato, por município e ano                                    |
| Indicadores | Os 4 indicadores pela agg_ e direto pelo fato dão o mesmo valor                                  |

O que mudou em relação ao Databricks: as tabelas são pastas no lake (comum.ler), e não nomes no catálogo.
"""

import sys

sys.path.insert(0, "/opt/airflow/pipeline")

from comum import criar_spark, ler, mostrar  # noqa: E402
from pyspark.sql import Window  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402

# Mesmos limites de validade do 06_gold_dimensoes.py.
INICIO_VALIDADE = "1900-01-01 00:00:00"
FIM_VALIDADE = "9999-12-31 00:00:00"

# Municípios do Atende.net (Treviso e Morro da Fumaça): não publicam função nem anulações.
ATENDE_NET = ["4218350", "4211207"]

AREAS = ["Administração", "Saúde", "Educação", "Urbanismo", "Outras", "Não informada"]
GRUPOS = ["Pessoal", "Custeio", "Investimento", "Outros"]

spark = criar_spark("amrec_08_testes_gold")

inicio_validade = F.to_timestamp(F.lit(INICIO_VALIDADE))
fim_validade = F.to_timestamp(F.lit(FIM_VALIDADE))

resultados = []


def registrar(grupo, teste, problemas, aviso=False):
    """Guarda o resultado de um teste. `problemas` é a quantidade de linhas com problema."""
    if problemas == 0:
        situacao = "OK"
    else:
        situacao = "AVISO" if aviso else "FALHOU"
    resultados.append((grupo, teste, situacao, problemas))
    print(f"{situacao:<7} {grupo:<12} {teste:<62} {problemas:>8,}")


def repetidas(df, colunas):
    """Linhas a mais do que chaves distintas (0 = a chave é única)."""
    return df.count() - df.select(*colunas).distinct().count()


# ---------------------------------------------------------------------------------------------------------
# Pipeline: as tabelas de controle mostram se cada execução passou por todas as camadas. Uma execução da
# Landing que não aparece no controle da Bronze ou da Silver indica que um script falhou ou não foi rodado.
# ---------------------------------------------------------------------------------------------------------

landing = (
    ler(spark, "controle", "controle_landing")
    .where(F.col("caminho").isNotNull() & (F.col("linhas") > 0))
    .select("tabela", "run_id")
    .distinct()
)
bronze = ler(spark, "controle", "controle_bronze").select("tabela", F.col("run_id_landing").alias("run_id")).distinct()
silver = ler(spark, "controle", "controle_silver").select("tabela", F.col("run_id_landing").alias("run_id")).distinct()

registrar("Pipeline", "execuções da Landing que não chegaram à Bronze",
          landing.join(bronze, ["tabela", "run_id"], "left_anti").count())
registrar("Pipeline", "execuções da Bronze que não chegaram à Silver",
          bronze.join(silver, ["tabela", "run_id"], "left_anti").count())

# A Gold tem que ter lido tudo o que a Silver processou (watermark do controle_gold).
for tabela in ["empenho", "anulacao_empenho"]:
    watermark = (
        ler(spark, "controle", "controle_gold")
        .where((F.col("tabela_gold") == "fato_empenho") & (F.col("tabela_silver") == tabela))
        .agg(F.max("watermark"))
        .first()[0]
    )
    pendentes = ler(spark, "silver", tabela)
    if watermark is not None:
        pendentes = pendentes.where(F.col("_processado_silver_em") > F.lit(watermark))
    registrar("Pipeline", f"linhas de {tabela} na Silver que a Gold não leu", pendentes.count())

# As tabelas da Silver lidas pela Gold precisam ter uma linha por chave.
CHAVES_SILVER = {
    "municipio": ["ibge"],
    "funcao": ["codigo"],
    "elemento_despesa": ["codigo"],
    "empenho": ["id_empenho"],
    "anulacao_empenho": ["id_empenho", "sequencia"],
}
for tabela, chave in CHAVES_SILVER.items():
    registrar("Pipeline", f"chaves repetidas em silver/{tabela}", repetidas(ler(spark, "silver", tabela), chave))


# ---------------------------------------------------------------------------------------------------------
# Estrutura: as 8 tabelas da Gold têm que existir com as colunas do modelo (docs/gold.md).
# ---------------------------------------------------------------------------------------------------------

COLUNAS_SCD = ["data_inicio", "data_fim", "registro_atual", "hash_atributos"]

COLUNAS_GOLD = {
    "dim_municipio": ["sk_municipio", "ibge", "nome", "fonte", "data_coleta", *COLUNAS_SCD],
    "dim_funcao": ["sk_funcao", "codigo", "nome", "area", *COLUNAS_SCD],
    "dim_elemento_despesa": ["sk_elemento", "codigo", "nome", "grupo_despesa", *COLUNAS_SCD],
    "dim_data": ["sk_data", "data", "ano", "trimestre", "mes", "ano_mes"],
    "fato_empenho": [
        "id_empenho", "sk_data", "sk_municipio", "sk_funcao", "sk_elemento", "ano", "entidade", "numero",
        "elemento_inferido", "valor_original", "valor_anulado", "valor_empenhado", "_processado_gold_em",
    ],
    "fato_populacao": ["sk_municipio", "ano", "populacao", "fonte"],
    "agg_empenhado_municipio_ano": [
        "ibge", "municipio", "fonte", "ano", "populacao", "empenhos", "empenhado_total", "empenhado_pessoal",
        "empenhado_custeio", "empenhado_investimento", "empenhado_outros_grupos", "empenhado_com_funcao",
        "empenhado_saude",
    ],
    "agg_empenhado_area": ["ibge", "municipio", "fonte", "ano", "area", "empenhado", "populacao"],
}

for tabela, colunas in COLUNAS_GOLD.items():
    existentes = ler(spark, "gold", tabela).columns
    faltando = [c for c in colunas if c not in existentes]
    if faltando:
        print(f"{tabela}: faltam as colunas {faltando}")
    registrar("Estrutura", f"colunas faltando em {tabela}", len(faltando))


# ---------------------------------------------------------------------------------------------------------
# Dimensões: nas dimensões com SCD tipo 2, as versões de cada chave formam uma linha do tempo. A primeira começa
# em 1900-01-01, cada versão começa onde a anterior terminou e a última (a atual) vai até 9999-12-31. Assim,
# qualquer data de emissão encontra exatamente uma versão.
# ---------------------------------------------------------------------------------------------------------

# dimensão: (chave natural, chave substituta, tabela da Silver, atributos que vêm da Silver)
DIMENSOES = {
    "dim_municipio": ("ibge", "sk_municipio", "municipio", ["nome", "fonte", "data_coleta"]),
    "dim_funcao": ("codigo", "sk_funcao", "funcao", ["nome"]),
    "dim_elemento_despesa": ("codigo", "sk_elemento", "elemento_despesa", ["nome"]),
}

for dim, (chave, sk, tabela_silver, atributos) in DIMENSOES.items():
    tabela = ler(spark, "gold", dim)
    versoes = tabela.where(F.col(chave).isNotNull())  # sem o membro -1

    # Fora do Databricks a sk é calculada no 06 (maior sk + 1, 2, 3...), então a unicidade precisa ser conferida.
    registrar("Dimensões", f"{sk} repetida", repetidas(tabela, [sk]))

    atuais_por_chave = versoes.groupBy(chave).agg(F.sum(F.col("registro_atual").cast("int")).alias("atuais"))
    registrar("Dimensões", f"{dim}: chaves sem exatamente uma versão atual",
              atuais_por_chave.where("atuais <> 1").count())

    janela = Window.partitionBy(chave).orderBy("data_inicio")
    linha_do_tempo = (
        versoes
        .withColumn("fim_anterior", F.lag("data_fim").over(janela))
        .withColumn("proximo_inicio", F.lead("data_inicio").over(janela))
    )
    fora = linha_do_tempo.where(
        (F.col("data_inicio") >= F.col("data_fim"))
        | (F.col("fim_anterior").isNull() & (F.col("data_inicio") != inicio_validade))
        | (F.col("fim_anterior").isNotNull() & (F.col("data_inicio") != F.col("fim_anterior")))
        | (F.col("proximo_inicio").isNull() & (F.col("data_fim") != fim_validade))
        | (F.col("registro_atual") != (F.col("data_fim") == fim_validade))
    ).count()
    registrar("Dimensões", f"{dim}: versões fora da linha do tempo", fora)

    # A versão atual de cada chave tem que ter os mesmos atributos da Silver.
    atual = versoes.where("registro_atual").select(chave, *atributos)
    origem = ler(spark, "silver", tabela_silver).select(chave, *atributos)
    registrar("Dimensões", f"{dim}: versão atual diferente da Silver",
              atual.exceptAll(origem).count() + origem.exceptAll(atual).count())

municipios_atuais = ler(spark, "gold", "dim_municipio").where("registro_atual").count()
registrar("Dimensões", "dim_municipio: diferença para os 12 municípios", abs(municipios_atuais - 12))

for dim, sk in [("dim_funcao", "sk_funcao"), ("dim_elemento_despesa", "sk_elemento")]:
    membros = ler(spark, "gold", dim).where(F.col(sk) == -1).count()
    registrar("Dimensões", f"{dim}: membro -1 faltando ou repetido", abs(membros - 1))

registrar("Dimensões", "dim_funcao: área fora da lista",
          ler(spark, "gold", "dim_funcao").where(F.col("area").isNull() | ~F.col("area").isin(AREAS)).count())
registrar("Dimensões", "dim_elemento_despesa: grupo fora da lista",
          ler(spark, "gold", "dim_elemento_despesa")
          .where(F.col("grupo_despesa").isNull() | ~F.col("grupo_despesa").isin(GRUPOS))
          .count())

# dim_data: todos os dias de 2023 a 2026, um por linha, com sk_data = yyyymmdd.
dim_data = ler(spark, "gold", "dim_data")
dias = spark.sql("SELECT explode(sequence(DATE'2023-01-01', DATE'2026-12-31', INTERVAL 1 DAY)) AS data")
registrar("Dimensões", "dim_data: dias faltando, a mais ou repetidos",
          dias.join(dim_data, "data", "left_anti").count()
          + dim_data.join(dias, "data", "left_anti").count()
          + repetidas(dim_data, ["data"]))
registrar("Dimensões", "dim_data: sk_data diferente da data",
          dim_data.where(F.col("sk_data") != F.date_format("data", "yyyyMMdd").cast("int")).count())


# ---------------------------------------------------------------------------------------------------------
# fato_empenho: cada empenho do fato é comparado com o que está na Silver (valores, anulações, data e a versão
# da dimensão para a qual ele aponta).
# ---------------------------------------------------------------------------------------------------------

fato = ler(spark, "gold", "fato_empenho")
empenho = ler(spark, "silver", "empenho")
anulado = (
    ler(spark, "silver", "anulacao_empenho")
    .groupBy("id_empenho")
    .agg(F.sum("valor").alias("anulado_silver"))
)
comparado = (
    fato.join(
        empenho.select("id_empenho", "ibge", "codigo_funcao", "codigo_elemento", "data_emissao", "valor"),
        "id_empenho",
    )
    .join(anulado, "id_empenho", "left")
)

registrar("Fato", "id_empenho repetido", repetidas(fato, ["id_empenho"]))
registrar("Fato", "empenhos da Silver que não estão no fato", empenho.join(fato, "id_empenho", "left_anti").count())
registrar("Fato", "empenhos do fato que não estão na Silver", fato.join(empenho, "id_empenho", "left_anti").count())
registrar("Fato", "valor original diferente da Silver",
          comparado.where(F.col("valor_original") != F.col("valor")).count())
registrar("Fato", "valor anulado diferente da Silver",
          comparado.where(F.col("valor_anulado") != F.coalesce(F.col("anulado_silver"), F.lit(0))).count())
registrar("Fato", "empenhado diferente de original − anulado",
          fato.where(F.col("valor_empenhado") != F.col("valor_original") - F.col("valor_anulado")).count())
registrar("Fato", "sk_data diferente da data de emissão",
          comparado.where(F.col("sk_data") != F.date_format("data_emissao", "yyyyMMdd").cast("int")).count())

algum_nulo = F.lit(False)
for coluna in ["id_empenho", "sk_data", "sk_municipio", "sk_funcao", "sk_elemento", "ano",
               "valor_original", "valor_anulado", "valor_empenhado"]:
    algum_nulo = algum_nulo | F.col(coluna).isNull()
registrar("Fato", "colunas obrigatórias nulas", fato.where(algum_nulo).count())

# SCD tipo 2 no fato: a sk tem que ser da mesma chave natural da Silver e da versão válida na data de emissão.
# Sem código na Silver, o empenho aponta para o membro -1.
momento = F.col("data_emissao").cast("timestamp")
for sk, dim, chave_dim, chave_silver in [
    ("sk_municipio", "dim_municipio", "ibge", "ibge"),
    ("sk_funcao", "dim_funcao", "codigo", "codigo_funcao"),
    ("sk_elemento", "dim_elemento_despesa", "codigo", "codigo_elemento"),
]:
    versoes = ler(spark, "gold", dim).select(sk, F.col(chave_dim).alias("chave_dim"), "data_inicio", "data_fim")
    versao_certa = (
        F.col("chave_dim").eqNullSafe(F.col(chave_silver))
        & (momento >= F.col("data_inicio"))
        & (momento < F.col("data_fim"))
    )
    sem_codigo_errado = (F.col(sk) != -1) | F.col("data_inicio").isNull()
    erradas = (
        comparado.join(versoes, sk, "left")
        .where(F.when(F.col(chave_silver).isNull(), sem_codigo_errado).otherwise(~versao_certa))
        .count()
    )
    registrar("Fato", f"{sk} na versão errada da {dim}", erradas)

# Avisos: dependem do que os portais publicam, e não de erro do pipeline.
registrar("Fato", "empenhado negativo (anulações maiores que o valor)",
          fato.where(F.col("valor_empenhado") < 0).count(), aviso=True)
atende = ler(spark, "gold", "dim_municipio").where(F.col("ibge").isin(ATENDE_NET)).select("sk_municipio")
registrar("Fato", "empenhos do Atende.net com função ou anulação",
          fato.join(atende, "sk_municipio", "left_semi")
          .where((F.col("sk_funcao") != -1) | (F.col("valor_anulado") != 0))
          .count(),
          aviso=True)


# ---------------------------------------------------------------------------------------------------------
# fato_populacao
# ---------------------------------------------------------------------------------------------------------

populacao = ler(spark, "gold", "fato_populacao")
esperado = (
    ler(spark, "gold", "dim_municipio").where("registro_atual").select("sk_municipio")
    .crossJoin(spark.range(2023, 2027).select(F.col("id").cast("smallint").alias("ano")))
)
registrar("População", "município e ano sem população",
          esperado.join(populacao.where(F.col("populacao") > 0), ["sk_municipio", "ano"], "left_anti").count())
registrar("População", "município e ano repetido", repetidas(populacao, ["sk_municipio", "ano"]))


# ---------------------------------------------------------------------------------------------------------
# Tabelas do dashboard: as tabelas agg_ são recalculadas aqui direto do fato e comparadas por município e ano.
# ---------------------------------------------------------------------------------------------------------

agg = ler(spark, "gold", "agg_empenhado_municipio_ano")
agg_area = ler(spark, "gold", "agg_empenhado_area")
municipio = ler(spark, "gold", "dim_municipio").select("sk_municipio", "ibge")

registrar("Agregados", "município e ano repetido na agg_empenhado_municipio_ano", repetidas(agg, ["ibge", "ano"]))
registrar("Agregados", "município, ano e área repetidos na agg_empenhado_area",
          repetidas(agg_area, ["ibge", "ano", "area"]))

do_fato = (
    fato.join(municipio, "sk_municipio")
    .groupBy("ibge", "ano")
    .agg(
        F.count(F.lit(1)).alias("empenhos"),
        F.sum("valor_empenhado").cast("decimal(18,2)").alias("empenhado_total"),
    )
)
da_agg = agg.select("ibge", "ano", "empenhos", "empenhado_total")
registrar("Agregados", "município e ano com empenhos ou empenhado diferente do fato",
          da_agg.exceptAll(do_fato).count() + do_fato.exceptAll(da_agg).count())

soma_grupos = (F.col("empenhado_pessoal") + F.col("empenhado_custeio")
               + F.col("empenhado_investimento") + F.col("empenhado_outros_grupos"))
registrar("Agregados", "pessoal + custeio + investimento + outros diferente do total",
          agg.where(soma_grupos != F.col("empenhado_total")).count())

# Somando as áreas, cada município e ano tem que dar o mesmo total e a mesma população da outra tabela.
por_area = agg_area.groupBy("ibge", "ano").agg(
    F.sum("empenhado").cast("decimal(18,2)").alias("empenhado_total"),
    F.max("populacao").alias("populacao"),
)
totais = agg.select("ibge", "ano", "empenhado_total", "populacao")
registrar("Agregados", "município e ano em que as áreas não batem com o total",
          por_area.exceptAll(totais).count() + totais.exceptAll(por_area).count())

registrar("Agregados", "linhas sem população",
          agg.where(F.col("populacao").isNull()).count() + agg_area.where(F.col("populacao").isNull()).count())


# ---------------------------------------------------------------------------------------------------------
# Indicadores: os 4 indicadores (docs/gold.md) são calculados de dois jeitos, pela agg_empenhado_municipio_ano,
# como no dashboard, e direto do fato. As somas de cada ano têm que ser iguais. Como na agg, a população só conta
# para o município e ano que tem empenho.
# ---------------------------------------------------------------------------------------------------------

pela_agg = agg.groupBy("ano").agg(
    F.sum("empenhado_total").alias("total"),
    F.sum("empenhado_pessoal").alias("pessoal"),
    F.sum("empenhado_saude").alias("saude"),
    F.sum("empenhado_com_funcao").alias("com_funcao"),
    F.sum("populacao").alias("populacao"),
)


def soma_se(condicao):
    return F.sum(F.when(condicao, F.col("valor_empenhado")).otherwise(F.lit(0)))


valores = (
    fato
    .join(ler(spark, "gold", "dim_funcao").select("sk_funcao", "area"), "sk_funcao")
    .join(ler(spark, "gold", "dim_elemento_despesa").select("sk_elemento", "grupo_despesa"), "sk_elemento")
    .groupBy("ano")
    .agg(
        F.sum("valor_empenhado").alias("total"),
        soma_se(F.col("grupo_despesa") == "Pessoal").alias("pessoal"),
        soma_se(F.col("area") == "Saúde").alias("saude"),
        soma_se(F.col("area") != "Não informada").alias("com_funcao"),
    )
)
populacao_com_empenho = (
    populacao.join(municipio, "sk_municipio")
    .join(do_fato.select("ibge", "ano"), ["ibge", "ano"], "left_semi")
    .groupBy("ano")
    .agg(F.sum("populacao").alias("populacao"))
)
pelo_fato = valores.join(populacao_com_empenho, "ano", "left")

diferente = F.lit(False)
for coluna in ["total", "pessoal", "saude", "com_funcao", "populacao"]:
    diferente = diferente | ~F.col(f"a.{coluna}").eqNullSafe(F.col(f"f.{coluna}"))
registrar("Indicadores", "anos em que a agg e o fato dão somas diferentes",
          pela_agg.alias("a").join(pelo_fato.alias("f"), "ano", "full").where(diferente).count())

indicadores = pela_agg.select(
    "ano",
    F.col("total").alias("total_empenhado"),
    F.round(F.col("total") / F.col("populacao"), 2).alias("empenhado_por_habitante"),
    F.round(F.col("pessoal") / F.col("total") * 100, 1).alias("pct_pessoal"),
    F.round(F.col("saude") / F.col("com_funcao") * 100, 1).alias("pct_saude"),
).orderBy("ano")
registrar("Indicadores", "anos com indicador fora do intervalo",
          indicadores.where((F.col("empenhado_por_habitante") <= 0)
                            | ~F.col("pct_pessoal").between(0, 100)
                            | ~F.col("pct_saude").between(0, 100))
          .count())

mostrar(indicadores)


# ---------------------------------------------------------------------------------------------------------
# Resultado
# ---------------------------------------------------------------------------------------------------------

mostrar(spark.createDataFrame(resultados, "grupo string, teste string, situacao string, problemas bigint"))

falhas = [r for r in resultados if r[2] == "FALHOU"]
avisos = [r for r in resultados if r[2] == "AVISO"]
print(f"{len(resultados)} testes: {len(resultados) - len(falhas) - len(avisos)} OK, "
      f"{len(falhas)} falharam, {len(avisos)} aviso(s)")

spark.stop()

if falhas:
    raise ValueError("Testes da Gold: " + "; ".join(f"{teste} ({problemas})" for _, teste, _, problemas in falhas))
