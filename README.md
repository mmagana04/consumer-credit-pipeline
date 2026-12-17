# Fintech Consumer Credit & Loan Pipeline

[![dbt build](https://github.com/mmagana04/consumer-credit-pipeline/actions/workflows/dbt_ci.yml/badge.svg)](https://github.com/mmagana04/consumer-credit-pipeline/actions/workflows/dbt_ci.yml)

An end-to-end ELT pipeline that extracts consumer loan and payment records with **Python**, lands them in an **AWS S3** raw zone with **boto3**, and transforms them with **dbt Core** into tested models for **credit risk, 30/60/90-day delinquency, and loan vintage performance**.

> **Status:** ✅ Complete. Extract, load, transform, test, dashboard, and CI/CD layers are all live. GitHub Actions rebuilds and tests the pipeline from S3 on every push and every Monday.

### 🔗 [Live dashboard → miguel-credit-risk.streamlit.app](https://miguel-credit-risk.streamlit.app)

![Consumer credit risk dashboard](docs/dashboard.png)

---

## Architecture

```mermaid
flowchart LR
    A[Python extractors<br/>requests + pandas] --> B[(Local raw CSVs)]
    B -->|boto3 upload| C[(AWS S3<br/>raw landing zone<br/>+ dated archive)]
    C -->|dbt-duckdb reads S3| D[Staging<br/>clean + type cast]
    D --> E[Intermediate<br/>days late, loan DPD]
    E --> F[Marts<br/>delinquency, vintage,<br/>borrower risk]
    F --> G[Streamlit dashboard]
    H[GitHub Actions CI] -.->|dbt build + tests<br/>on push & weekly| D
```

---

## Results

Delinquency on the **open loan book** as of the reporting date (Oct 31, 2026): **6,335 open loans, $101.1M outstanding.**

| Credit band | Auto 30+ DPD | Personal 30+ DPD | Student 30+ DPD |
|---|---|---|---|
| 740+ super-prime | 0.7% | 0.0% | 0.5% |
| 670–739 prime | 1.9% | 1.5% | 1.7% |
| 580–669 near-prime | 7.9% | 7.8% | 8.0% |
| <580 subprime | **18.8%** | **13.9%** | **19.1%** |
| **All bands** | 3.8% | 3.4% | 3.7% |

**Overall 30+ DPD rate: 3.7% · 60+ DPD rate: 2.9%**

**Key findings**
- **Credit score is the strongest risk driver.** Subprime borrowers are 30+ days delinquent at roughly **10–25x the rate** of prime borrowers in every product.
- **Risk climbs steeply below 670.** Moving from prime to near-prime raises delinquency about **4–5x**, which is where tighter underwriting or pricing would matter most.
- **Auto holds the largest exposure** ($42.4M outstanding, 42% of the book), so its subprime segment carries the most dollar risk even though it's only 80 loans.

*Source: `mart_delinquency_rates`. Data is synthetic (see [Data](#data)).*

---

## Data models

| Layer | Model | Grain | What it does |
|---|---|---|---|
| Staging | `stg_borrowers` | borrower | Type casting, credit score bands |
| Staging | `stg_loans` | loan | Type casting, origination vintage quarter |
| Staging | `stg_payments` | installment | Type casting, paid flag |
| Intermediate | `int_installments_days_late` | installment | Days late per installment as of the reporting date |
| Intermediate | `int_loan_status` | loan | Current DPD, outstanding principal, loan status |
| Mart | `fct_loan_performance` | loan | Core fact table with delinquency flags |
| Mart | `mart_delinquency_rates` | product × credit band | 30/60/90 DPD rates (count- and balance-based) with subtotals |
| Mart | `mart_vintage_performance` | quarter × product | Ever-30+, charge-off and paid-off rates by vintage |
| Mart | `dim_borrower_risk` | borrower | DTI, worst DPD, rule-based risk tier |

## Key metrics

- **Days past due (DPD):** days since the oldest unpaid installment was due
- **30/60/90+ delinquency rate:** share of open loans (and of open balance) at 30+, 60+, 90+ DPD
- **Ever-30+ rate:** share of a vintage that has *ever* been 30+ days late (an early-warning signal)
- **Charge-off:** loans 180+ DPD
- **Borrower risk tier:** low / medium / high, based on credit score, DTI and current delinquency

## Data quality

**24 automated tests** run on every `dbt build`, locally and in CI:
- **Generic tests:** `unique`, `not_null`, `accepted_values`, and `relationships` (every loan has a borrower, every payment has a loan)
- **Custom tests:**
  - delinquency rates stay between 0 and 1, and DPD60 ≤ DPD30
  - no payment is due or made before its loan was originated
  - outstanding principal is never negative and never exceeds the original principal

---

## Data

Real consumer loan payment histories are private, so `extract/generate_loans.py` builds a realistic synthetic dataset (~5,000 borrowers, ~8,000 loans, ~193,000 monthly installments):
- risk-based pricing (lower credit score → higher APR)
- delinquency probability driven by credit score
- **roll rates**: once a loan misses a payment, it's likely to keep missing, so delinquency deepens realistically
- loans 6+ payments behind are charged off

`extract/extract_hmda.py` also pulls **real public mortgage data** from the CFPB HMDA API using `requests`, with retries and streaming.

---

## Tech stack

| Layer | Tools |
|---|---|
| Extract | Python, `requests`, `pandas`, `numpy` |
| Load | AWS S3, `boto3`, AWS CLI, IAM |
| Transform & test | dbt Core 1.x, DuckDB (`dbt-duckdb`), SQL |
| Dashboard | Streamlit, Altair, Streamlit Community Cloud |
| Orchestration / CI | GitHub Actions (push, pull request, weekly schedule) |
| Version control | Git, GitHub |
| Dev environment | VS Code, Python venv, AI coding assistants (Claude Code) |

## Project structure

```
consumer-credit-pipeline/
├── extract/
│   ├── generate_loans.py      # synthetic borrowers, loans, installments
│   └── extract_hmda.py        # real public loan data from the CFPB API
├── load/
│   └── upload_to_s3.py        # boto3 upload to s3://<bucket>/raw/ + dated archive
├── dbt/
│   ├── models/
│   │   ├── staging/
│   │   ├── intermediate/
│   │   └── marts/
│   ├── tests/                 # custom data-quality tests
│   ├── macros/                # reporting date, delinquency buckets
│   ├── dbt_project.yml
│   └── profiles.yml           # local + s3 targets (no secrets)
├── dashboard/
│   ├── app.py                 # Streamlit dashboard
│   ├── export_marts.py        # exports dbt marts for the dashboard
│   └── data/                  # mart exports (serving layer)
├── .github/workflows/
│   └── dbt_ci.yml             # CI: dbt build + tests from S3
├── requirements.txt
└── .env.example
```

---

## How to run

**Requirements:** Python 3.11–3.13 and an AWS account (for the S3 steps)

```bash
# 1. environment
python3.13 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. extract
python extract/generate_loans.py

# 3. transform + test locally
cd dbt
dbt build
```

**Run against S3**

```bash
# one-time setup
aws configure                          # credentials for an IAM user with S3 access
aws s3 mb s3://<your-bucket> --region us-east-2
cp .env.example .env                   # set S3_BUCKET and AWS_REGION

# load, then transform straight from S3
python load/upload_to_s3.py
cd dbt
RAW_DATA_PATH=s3://<your-bucket>/raw dbt build --target s3
```

**Preview results**

```bash
dbt show --select mart_delinquency_rates --limit 20
```

---

## What I learned

- **Pin your dependencies.** `pip install dbt-core` started installing dbt 2.0, a different engine. I pinned `dbt-core>=1.11,<2.0`. I also found a separate global dbt binary silently taking priority over my virtual environment, and traced it with `which dbt`.
- **Newest isn't always compatible.** Python 3.15 was too new for dbt's dependencies, so I rebuilt the environment on Python 3.13.
- **Keep up with tool deprecations.** dbt moved generic test parameters under an `arguments:` key, so I migrated the schema tests to the new format.
- **Cloud config has to agree everywhere.** The AWS CLI, the S3 bucket and the dbt profile all needed the same region (`us-east-2`).
- **Credential hygiene.** I used a dedicated IAM user for the pipeline (not the root account), stored keys only in the AWS CLI credential chain (never in code or `.env`), git-ignored all local config, and rotated keys when they were exposed.
- **Least privilege in CI.** GitHub Actions uses its own IAM user that can only *read* one bucket, with keys stored as encrypted GitHub secrets. The workflow also falls back to generating data locally if no secrets are configured, so forks still pass.

---

## Roadmap

- [x] Synthetic data generator and HMDA API extractor
- [x] S3 raw landing zone with boto3 and dated archive
- [x] dbt staging → intermediate → marts
- [x] 24 data-quality tests (generic + custom)
- [x] dbt reading directly from S3
- [x] Interactive Streamlit dashboard, deployed on Streamlit Community Cloud
- [x] CI/CD with GitHub Actions (push, pull request, weekly schedule)
- [x] Least-privilege IAM policy scoped to the single bucket
- [ ] Incremental models for payments

---

**Miguel Magana** · Data Analytics @ WGU
