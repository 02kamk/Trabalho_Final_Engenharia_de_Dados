# Despesas públicas da AMREC

Base de dados das despesas dos 12 municípios da Associação dos Municípios da Região Carbonífera (AMREC), em Santa Catarina, de 2023 a 2026. O exercício de 2026 é parcial.

| Etapa | Onde |
| --- | --- |
| Coleta | `notebooks/coleta.ipynb` · [Coleta da AMREC](coleta-amrec.md) |
| Inventário das fontes | [Fontes e inventário](fontes.md) |
| Modelo (15 tabelas em 3FN) | [Modelo de dados](modelo.md) · `sql/origem.sql` |
| Tratamento | `notebooks/tratamento.ipynb` |
| Carga e validação | [Banco de origem](banco.md) · [Validação](validacao.md) · `sql/carga.sql` · `sql/validacao.sql` |
| Arquitetura | [Arquitetura](arquitetura.md) |
| Pipeline (Landing, Bronze, Silver e Gold) | [Pipeline no Azure com Airflow](azure.md) · `pipeline/` · `dags/` · `compose.pipeline.yml` |
| Modelo dimensional e indicadores | [Camada Gold](gold.md) |
| Dashboard | [Dashboard](dashboard.md) · `Power BI/` |
| Lakehouse no Databricks (substituído) | [Lakehouse no Databricks](databricks.md) · `databricks/` |
| MVP local (substituído) | [MinIO e Airflow](minio.md) · `compose.airflow.yml` |
