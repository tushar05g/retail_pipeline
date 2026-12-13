# Retail Sales Pipeline

ETL for the Online Retail II dataset: read the raw file, clean it with eight rules,
load a star schema into MySQL, and serve it with FastAPI.

Layers: **raw** (untouched copy, `data/raw/`) -> **silver** (cleaned rows, `data/silver/`) -> **gold** (star schema in MySQL).

## Setup

You need Python 3.10+ and Docker.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
docker compose up -d               # starts MySQL 8, wait until it is healthy
```

Download Online Retail II from Kaggle and put the file in `data/source/`.
Either the original `.xlsx` (both sheets) or the Kaggle `.csv` works.
The three reference CSVs are already in `data/reference/`.

## Run the pipeline

```bash
python -m pipeline.run
```

It takes about 1-2 minutes. Running it again gives the same row counts, because the
tables are emptied and reloaded inside one transaction. Use `--no-db` to stop after cleaning.

## Start the API

```bash
uvicorn api.main:app --port 8000
```

Interactive docs: http://localhost:8000/docs

```bash
curl localhost:8000/health
curl localhost:8000/customers/13085/summary
curl "localhost:8000/products/top?month=2011-03&limit=5"
curl "localhost:8000/kpis/monthly?start=2010-11&end=2010-12&region=UK%20%26%20Ireland"
curl localhost:8000/data-quality/summary
```

*(On Windows PowerShell, use `curl.exe` instead of `curl`, since `curl` is an alias for `Invoke-WebRequest`.)*

## Tests

```bash
pytest
```

`tests/test_rules.py` covers R2 and R7. `tests/test_api.py` needs the pipeline to have run first
(it skips itself otherwise).

## Project layout

```
pipeline/   config, extract (raw), clean (silver, rules R1-R8), load (gold), run
api/        FastAPI app
schema.sql  CREATE TABLE statements
tests/
ASSUMPTIONS.md   decisions, by rule number
RESULTS.md       the requested numbers
```

## What I would do next

- Incremental loads instead of truncate and reload.
- Load silver into MySQL staging tables (`stg_*`) as well as files.
- Run the API tests against a throwaway database in CI.
