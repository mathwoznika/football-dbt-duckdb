# football-dbt-duckdb

End-to-end data pipeline for Brazilian football, focused on Coritiba: it extracts from
API-Football, models the data with dbt on DuckDB, serves it through a FastAPI API and shows
it in a React front end. Personal project to practice the modern data stack outside work.

```
API-Football ──► extrair.py ──► data/raw (JSON, versioned by day)
                                     │
                                     ▼
                      dbt on DuckDB: bronze → silver → gold
                                     │
                     sincronizar.py  ▼
                            PostgreSQL ──► FastAPI ──► React (Vite + TypeScript)

Dagster schedules extraction and transformation.
```

## What's inside

| Part | Tech | Notes |
|---|---|---|
| Extraction | Python | Rate-limited client, a priority queue that fits the daily request budget, raw JSON versioned by day for datasets that change after the fact (transfers, coaches) |
| Transformation | dbt + DuckDB | 49 models in bronze, silver and gold, with schema tests and 13 singular tests |
| Serving | PostgreSQL + FastAPI | Gold copied to Postgres; the API runs the same SQL on DuckDB (local) or Postgres (compose), and `verificar_bancos.py` checks both return the same answers |
| Front end | React + TypeScript (Vite) | 9 pages: clubs, matches, players, competitions and analyses |
| Orchestration | Dagster | Daily extraction and dbt build as assets |
| Tests | Python | Extractor tests that run without network: queue, validity and versioning |

Design decisions and the reasoning behind them are in [docs/contexto.md](docs/contexto.md)
(in Portuguese).

## Running it

You need Docker and an [API-Football](https://www.api-football.com/) key (the free plan covers
the 2022–2024 seasons, 100 requests a day).

```bash
cp .env.example .env          # set API_FOOTBALL_KEY and API_FOOTBALL_URL
python -m venv env && env/bin/pip install -r requirements-pipeline.txt -r requirements-api.txt
env/bin/python extrair.py --simular   # what the next run would request, with no API calls
env/bin/python extrair.py             # extraction, once a day
docker compose up -d --build          # web :8080 · api :8000 · postgres :5432
```

Orchestration is optional: `docker compose --profile orquestracao up -d dagster` (UI on
:3000). Raw data and the DuckDB file are not versioned; run the extraction to build them.

## Status

Working on the free plan with three seasons. Next: the current season on the paid plan and a
match outcome model (`ml/`, paused).
