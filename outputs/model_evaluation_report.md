# Context Sentinel — Model Validation & Accuracy Report

**Generated (UTC):** `2026-12-23T18:38:55.492676+00:00`  
**Alert Classification Cutoff:** `risk_score >= 45.0` (`Medium` / `High` tier)  
**Models Evaluated:** Static Rules Baseline, Unsupervised `IsolationForest` (`n_estimators=150`), Behavioral `LightGBM` (`n_estimators=90, max_depth=4`), and Full **Behavior + Graph `LightGBM` (`n_estimators=120, max_depth=4`) + SHAP TreeExplainer**.

---

## 1. Controlled Scenario Cohort (25 Customers, 982 Events, 4 Fraud Cases)

| Model Architecture | Accuracy | Precision | Recall | F1-Score | FPR | Precision@4 | PR-AUC | ROC-AUC | Confusion (`TP/FP/TN/FN`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Static Rules** | `0.6000` | `0.1250` | `0.2500` | `0.1667` | `0.3333` | `0.25` | `0.2450` | `0.4583` | `1/7/14/3` |
| **IsolationForest Only** | `0.8400` | `0.5000` | `0.7500` | `0.6000` | `0.1429` | `0.50` | `0.6845` | `0.9167` | `3/3/18/1` |
| **Behavior-Only (LGB + Iso)** | `0.9200` | `0.6667` | `1.0000` | `0.8000` | `0.0952` | `0.75` | `0.9167` | `0.9762` | `4/2/19/0` |
| **Behavior + Graph (Full Fusion)** | `1.0000` | `1.0000` | `1.0000` | `1.0000` | `0.0000` | `1.00` | `1.0000` | `1.0000` | `4/0/21/0` |

### Scenario Score Breakdown & Top SHAP Drivers

| Case ID | Scenario | Fraud? | Static Rule | IsolationForest | Behavior-Only | Graph | **Final Risk (Tier)** | Top 2 SHAP Drivers |
|---|---|---:|---:|---:|---:|---:|---|---|
| `CASE_0002` | `planted_ato_intl_burst` | `Yes` | `100.00` | `100.00` | `99.73` | `40.00` | **`99.91 (High)`** | `max_amount_zscore (+4.20); new_device_count_48h (+1.89)` |
| `CASE_0005` | `planted_shared_device_ring` | `Yes` | `0.00` | `48.55` | `89.39` | `81.00` | **`93.53 (High)`** | `max_amount_zscore (+4.19); new_device_count_48h (+1.90)` |
| `CASE_0006` | `planted_shared_device_ring` | `Yes` | `0.00` | `41.91` | `52.25` | `81.00` | **`85.70 (High)`** | `max_amount_zscore (+3.95); new_device_count_48h (+1.89)` |
| `CASE_0007` | `planted_shared_device_ring` | `Yes` | `0.00` | `57.11` | `90.15` | `100.00` | **`94.40 (High)`** | `max_amount_zscore (+4.19); new_device_count_48h (+1.89)` |
| `CASE_0009` | `benign_travel_lookalike` | `No` | `100.00` | `74.00` | `74.13` | `0.00` | **`13.76 (Low)`** | `max_amount_zscore (+2.57); isolation_score (+0.58)` |
| `CASE_0014` | `benign_device_upgrade` | `No` | `0.00` | `49.98` | `59.19` | `0.00` | **`15.84 (Low)`** | `max_amount_zscore (+1.99); new_device_count_48h (+0.99)` |
| `CASE_0021` | `benign_cold_start` | `No` | `0.00` | `49.26` | `9.05` | `0.00` | **`5.96 (Low)`** | `new_ip_count_48h (+0.05); new_counterparty_count_48h (+0.02)` |

**Holdout Split Check (excluding 2 reviewed cases -> 23 unreviewed cases, 3 unreviewed fraud):** Behavior + Graph achieved `Precision@3 = 1.00`, `Recall = 1.00`, `FPR = 0.0000`.

---

## 2. Multi-Seed Noisy Stress Evaluation (3 Seeds × 500 Accounts = 1500 Accounts, 49536 Events)

Evaluates generalizability across unseen cohorts (`seeds=[777, 1024, 2026]`) containing shared corporate NAT/utility super-nodes (`degree > 15`), travelers who forgot travel notices, personal phone upgrades, and borderline stealth mule transfers (mean end-to-end runtime: `0.871s` per 500 accounts).

| Model Architecture | Accuracy (Mean ± Std) | Precision | Recall | F1-Score | FPR | Precision@20 | PR-AUC | ROC-AUC |
|---|---|---|---|---|---|---|---|---|
| **Static Rules** | `0.7733 ± 0.0081` | `0.0924` | `0.4000` | `0.1501` | `0.2070` | `0.5000` | `0.2734` | `0.5951` |
| **IsolationForest Only** | `0.9000 ± 0.0028` | `0.3084` | `0.8133` | `0.4469` | `0.0954` | `0.6167` | `0.6561` | `0.9603` |
| **Behavior-Only (LGB + Iso)** | `0.9787 ± 0.0041` | `0.7291` | `0.9333` | `0.8156` | `0.0190` | `0.9167` | `0.9347` | `0.9951` |
| **Behavior + Graph (Full Fusion)** | `0.9947 ± 0.0009` | `1.0000` | `0.8933` | `0.9436` | `0.0000` | `1.0000` | `0.9822` | `0.9988` |

---

## 3. 5-Fold Stratified Cross-Validation on Calibration Prior Corpus (`seed=101`, `n=610`)

| Classifier Configuration | Samples (Positives) | 5-Fold Accuracy | 5-Fold F1-Score | 5-Fold PR-AUC | 5-Fold ROC-AUC |
|---|---:|---|---|---|---|
| **LightGBM (Behavior-Only Features)** | `610 (190)` | `0.9754 ± 0.0090` | `0.9613 ± 0.0140` | `0.9927 ± 0.0062` | `0.9967 ± 0.0028` |
| **LightGBM (Behavior + Graph Features)** | `610 (190)` | `1.0000 ± 0.0000` | `1.0000 ± 0.0000` | `1.0000 ± 0.0000` | `1.0000 ± 0.0000` |

---

## 4. Unseen CSV Ledger Validation (`POST /api/v1/ingest/csv` Pipeline)

### File: `data/test_unseen_cohort.csv` (`canonical_context_sentinel`)
- **Rows / Customers:** `111` rows across `23` unseen customers | **Delayed Arrivals (`observed_at > event_time`):** `3` | **Pruned Benign Hubs (`deg > 15`):** `U_CP_GROCERY, U_CP_UTILITY_HUB, U_IP_CORP_NAT_HUB`

| Case ID | Final Risk (Tier) | Static Rule | IsolationForest | Behavior-Only | Graph |
|---|---|---:|---:|---:|---:|
| `CSV_UNSEEN_CUST_01` | **`99.88 (High)`** | `100.00` | `100.00` | `99.67` | `0.00` |
| `CSV_UNSEEN_CUST_03` | **`94.30 (High)`** | `0.00` | `54.15` | `90.94` | `61.00` |
| `CSV_UNSEEN_CUST_04` | **`93.91 (High)`** | `0.00` | `50.95` | `90.36` | `61.00` |
| `CSV_UNSEEN_CUST_02` | **`93.59 (High)`** | `0.00` | `48.87` | `89.61` | `61.00` |
| `CSV_UNSEEN_CUST_05` | **`15.51 (Low)`** | `80.00` | `71.01` | `90.18` | `0.00` |
| `CSV_UNSEEN_CUST_06` | **`8.51 (Low)`** | `0.00` | `68.15` | `13.47` | `0.00` |

### File: `data/test_unseen_ibm_aml.csv` (`ibm_aml_hi_small`)
- **Rows / Customers:** `18` rows across `4` unseen customers | **Delayed Arrivals (`observed_at > event_time`):** `0` | **Pruned Benign Hubs (`deg > 15`):** `None`
- **Outcome Labels Stripped Pre-Scoring (Post-Hoc Check):** Caught **`2 / 2`** labeled laundering accounts.

| Case ID | Final Risk (Tier) | Static Rule | IsolationForest | Behavior-Only | Graph |
|---|---|---:|---:|---:|---:|
| `CSV_IBM_AC_LAUNDER_901` | **`85.82 (High)`** | `0.00` | `56.40` | `54.35` | `18.00` |
| `CSV_IBM_AC_LAUNDER_902` | **`76.80 (High)`** | `0.00` | `0.00` | `32.98` | `18.00` |
| `CSV_IBM_AC_RETAIL_102` | **`12.43 (Low)`** | `0.00` | `100.00` | `20.01` | `0.00` |
| `CSV_IBM_AC_RETAIL_101` | **`2.60 (Low)`** | `0.00` | `21.26` | `3.96` | `0.00` |

---

## 5. How to Reproduce Locally

```bash
.venv/bin/python scripts/run_model_tests.py
.venv/bin/python -m pytest tests/test_engines.py -v
```
