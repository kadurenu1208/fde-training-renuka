# AI Algorithm & Model Recommendation Report: Telecom Customer Churn Prediction Platform

| Field | Value |
|-------|-------|
| Skill | `.agents/skills/ai-algorithm-model-selector/SKILL.md` |
| Input | `apps/customer-churn-prediction/docs/customer-churn-prediction-requirements.md` (v0.1 Draft) |
| Template | `.agents/skills/ai-algorithm-model-selector/templates/algorithm-recommendation-template.md` |
| Date | 2027-01-01 |
| Status | Draft, pending data science review |

---

## 1. Executive Summary

A global telecom provider with about 18 million customers loses about 18% of them each year. Today it finds at-risk customers with manual SQL reports and fixed rules such as "no login for 30 days". These rules raise many false alarms and find churners too late. The business wants every customer scored daily for the probability of churning within the next 90 days. Each score must come with its top five drivers in business language, must reach the CRM within 500 ms (p95) at up to 5,000 requests per second, and must run on the existing Azure stack (Azure ML, AKS + KServe, Feast, MLflow) for no more than USD 600,000 a year, without depending on GPUs.

This is a **supervised binary classification problem on structured, tabular, time-stamped data**. That is the classical-ML sweet spot: a rule engine is too weak (the patterns are hidden and interact), while deep learning and GenAI add cost and opacity without improving accuracy on tabular data. The recommended model is **LightGBM** (gradient-boosted decision trees), trained on monthly customer snapshots with point-in-time features. It is calibrated with isotonic regression and explained with **TreeSHAP**, whose exact additive attributions meet the "drivers plus base value equal the score within 1%" acceptance criterion. **CatBoost** is the alternative if high-cardinality categorical features (device model, tariff, region) dominate. A **weight-of-evidence logistic regression scorecard** is the baseline and the regulator-friendly fallback.

Expected performance on an out-of-time holdout is a **ROC-AUC of about 0.86–0.92**, with low-millisecond CPU inference. The ROC-AUC gate of at least 0.90 is reachable but not certain. **Requiring precision of at least 85% and recall of at least 80% at the same operating point, with an 18% churn rate, is very ambitious for telecom churn** and should be confirmed with the business early (see section 12, risk R1). Overall confidence: **Medium-High**. The algorithm choice is high-confidence; whether the accuracy gates are achievable is the main uncertainty.

---

## 2. Business Problem Analysis

* **Business objective**: Cut annual churn from 18% to below 14% by finding at-risk customers early enough to retain them, and make retention spend more efficient.
* **Current process**: Manual SQL reports, static rules ("no login for 30 days"), complaint and escalation signals, and contract-expiry alerts. Retention teams react after the customer has effectively decided to leave.
* **Pain points**: Many false positives that waste retention offers; hidden multi-signal patterns are missed; interventions come late; no explanation of *why* a customer is at risk; lost revenue and higher acquisition cost.
* **Expected outcome**: A daily ranked risk list for Marketing, a real-time risk score and drivers in the CRM sidebar, and measurable uplift in campaign conversion.
* **Success criteria**:
  * *Business KPIs*: churn below 14% (G-1), campaign conversion +25% (G-2), acquisition cost −15% (G-3), customer lifetime value +10% (G-4).
  * *Technical KPIs*: precision ≥ 85%, recall ≥ 80%, ROC-AUC ≥ 0.90 (G-5 / NFR-05); 100% of scores carry SHAP drivers (G-6); p95 latency < 500 ms at 5,000 req/s (NFR-01/02); 18 million customers scored in ≤ 4 h (NFR-03); < 3% degradation between retrains (NFR-06).
* **Stakeholders**: Customer Success (primary user), Marketing, Sales, Support, Executive sponsor, Data Science, Business Analysts, Data Protection Officer / Security.
* **Constraints**:
  * *Budget*: ≤ USD 600,000 a year, limited GPU, so CPU-first.
  * *Platform*: Azure ML, ADLS Gen2, Event Hubs, AKS + KServe, Feast, MLflow, Prometheus/Grafana, GitHub Actions.
  * *Regulatory*: GDPR, ISO 27001, SOC 2. Masking, role-based access, audit logging, and the right to erasure within 30 days.
  * *Explainability*: mandatory on every score shown to staff (BR-03), and promotion is blocked without an explainer.
  * *Latency*: p95 < 500 ms real-time; 4-hour overnight batch window.

---

## 3. AI Suitability Assessment

* **Alternatives considered**:

  | Alternative | Verdict | Reason |
  | :--- | :--- | :--- |
  | Business rules / decision rules | ❌ Insufficient alone | This is today's approach. Fixed thresholds can't combine 240 interacting signals (billing shocks × falling usage × support friction × contract stage), which causes the false positives and missed churners. Rules are kept as **guardrails** (for example, exclude customers already in collections) and as a sanity baseline. |
  | SQL reports / BI dashboards | ❌ Descriptive only | They show who *has* churned, not who *will*, and give no per-customer probability or drivers. BI is kept for the executive KPI dashboard (FR-RPT-01). |
  | Search / RAG | ❌ Not applicable | The need is predicting from numeric behaviour, not retrieving knowledge. |
  | Workflow automation (RPA) | ➖ Complementary | Useful *after* scoring to route high-risk customers to campaigns; it doesn't produce the score. |
  | Mathematical optimisation | ➖ Phase 2 complement | Once offer costs are known (open question Q-2), an optimiser can pick *which* offer to give *whom* under a budget. It consumes the churn score rather than replacing it. |
  | Generative AI / LLMs | ❌ Not for scoring | Tokens cost money on every call: 18 million daily scores would blow the budget. LLMs are also non-deterministic and poorly calibrated on tabular data. Even "drivers in business language" (FR-EXPL-02) is best done with a **deterministic feature-to-phrase lookup**, not an LLM. |
  | Deep learning (TabNet, FT-Transformer) | ❌ Not justified | No accuracy gain over GBDTs on tabular data in most benchmarks, needs GPUs, and is harder to explain. |

* **Why ML is recommended**: The label is plentiful (five years of history, about 18% positive), the inputs are structured, and the signal lies in non-linear interactions that supervised gradient boosting captures well. A calibrated probability enables ranking, threshold tuning per campaign budget, and expected-value targeting, none of which rules can do. ML adds measurable value over the current rules on every KPI in section 2.
* **Why ML is not recommended**: Not applicable. Classical ML is warranted; GenAI and deep learning are not.

---

## 4. Problem Classification

* **ML task category**: **Binary classification**: will customer *i* churn within (t, t + 90 days]? It is reported as a calibrated probability between 0 and 1 and grouped into risk bands by decile (A-7).
* **Data modality**: **Structured tabular** with a **time-series and event** component (monthly and daily usage aggregates, billing history, support tickets, digital sessions). Call transcripts are unstructured text, Phase 2 only, and subject to DPO approval (Q-5).
* **Learning paradigm**: **Supervised learning** (labelled history), with optional survival analysis and uplift modelling as Phase 2 extensions.
* **Execution mode**: **Hybrid**:
  * offline daily batch scoring of all 18 million customers (FR-SCORE-01);
  * real-time online scoring for CRM lookups from Feast online features (FR-SCORE-03);
  * stale batch-score fallback (FR-SCORE-05).
* **Classification reasoning**: The business decision is binary (intervene or not), the horizon is fixed (90 days), and labels are defined by a clear rule (BR-01: terminated, or inactive > 90 consecutive days). Regression (time-to-churn) and survival framings were considered. They add value for *timing* offers but not for the MVP's ranking need, so they're placed in Phase 2 (see section 6).

---

## 5. Data Assessment

### Data Type
* Structured / relational (customer master, contracts, billing, marketing responses)
* Time-series and event aggregates (usage, digital sessions; streamed via Event Hubs)
* Semi-structured (support ticket metadata)
* Unstructured text (call transcripts: Phase 2, conditional on DPO approval)

### Data Quality
* **Dataset size**: About 900 million monthly activity records; 18 million customers; 5 years of history. As a customer-month training panel this is hundreds of millions of rows, more than training needs, so negatives can be down-sampled and the most recent 24–36 months used (see section 9).
* **Features**: About 240 raw features: mostly numeric (usage, billing, tenure, ticket counts, CSAT), some low- to medium-cardinality categorical (plan, contract type, payment method), and some high-cardinality categorical (device model, region or cell site, tariff code). Engineered features (trends, ratios, recency) will add about 100–200 more.
* **Label availability**: Fully labelled via BR-01. **Label latency caveat**: the inactivity-based churn definition means a label for snapshot date *t* is only final at about *t* + 180 days (90-day horizon plus 90-day inactivity window). The most recent ~6 months of snapshots therefore can't be used for training or evaluation.
* **Missing values**: About 8% overall (moderate), concentrated in demographics. Missingness is probably informative (for example, no app usage), so it's handled natively by GBDTs rather than imputed away.
* **Class imbalance**: About 18% positive. Moderately imbalanced, **not** severe, so heavy resampling isn't needed.
* **Outliers**: Billing spikes (FR-DATA-02 caps values beyond 6σ of the customer's own history) and roaming bursts. Tree models are robust to them; capping matters more for the linear baseline.
* **Historical depth**: 5 years, which is enough to cover seasonality (holidays, contract renewal cycles) and to validate out of time across several periods.
* **Overall data quality**: **Medium-High**. There's plenty of volume and labels. Risks are duplicate customer records and inconsistent addresses (FR-DATA-02), late feeds (FR-DATA-05), possible label inconsistency over five years (A-1), and **leakage** (see section 12).

---

## 6. Recommended Learning Paradigm

* **Selected paradigm**: **Supervised learning: gradient-boosted decision trees on point-in-time tabular features.**
* **Justification**:
  * Labels are plentiful and well defined; the target is binary at a fixed horizon.
  * GBDTs are consistently the strongest model family on mid-to-large tabular data, train on CPU, and give exact, additive TreeSHAP explanations, which satisfies FR-EXPL-01's "contributions + base value = score ± 1%" acceptance test by construction.
  * Inference is around 1–5 ms per row on CPU, well inside the 500 ms budget.
* **Alternatives considered**:

  | Paradigm | Decision | Reason |
  | :--- | :--- | :--- |
  | Unsupervised (segmentation) | Complement only | Useful for Marketing personas and drift analysis, not for a churn probability. |
  | Survival analysis (Cox PH, Random Survival Forest, XGBoost-AFT) | **Phase 2** | Predicts *when* a customer will churn, which helps time offers. It adds complexity that the MVP's 90-day ranking doesn't need. |
  | Uplift / causal modelling (two-model or X-learner) | **Phase 2 (high value)** | Churn risk ≠ "persuadable". Targeting customers whose churn *responds* to an offer directly drives G-2 (+25% conversion). It needs randomised campaign data, which the Phase 2 feedback loop provides. |
  | Deep learning / transfer learning | Rejected | No tabular gain, needs GPU, opaque. |
  | Generative AI / RAG | Rejected | Wrong tool for tabular scoring; cost and non-determinism. |
  | Reinforcement learning | Rejected | No safe environment to learn intervention policies in; uplift modelling plus A/B tests achieve the goal more simply. |

---

## 7. Top Three Algorithms

### Rank 1 (Recommended): LightGBM
* **Model category**: Gradient-boosted decision trees (histogram-based, leaf-wise growth).
* **Specific implementation**: `lightgbm` 4.x (Python), objective `binary`, early stopping on an out-of-time validation fold. Probabilities calibrated with isotonic regression (`CalibratedClassifierCV`, prefit). Explainer: `shap.TreeExplainer` (exact TreeSHAP). Serialised to ONNX or the native format for KServe.
* **Why recommended**:
  * **Business fit and data suitability**: Handles 240+ mixed features, native missing values (no fragile imputation) and moderate imbalance (`scale_pos_weight` / `is_unbalance`). Histogram binning keeps training of a down-sampled panel of tens of millions of rows to well under an hour on a single large Azure CPU node, so weekly retraining (FR-MLOP-01) is cheap.
  * **Performance within the latency budget**: Typically the top or joint-top performer on churn tabular benchmarks (expected ROC-AUC about 0.86–0.92). Inference is about 1–5 ms per row on CPU, and batch-scoring 18 million rows takes minutes, far inside the 4-hour window.
  * **Explainability and production readiness**: Exact TreeSHAP in milliseconds per prediction supports top-5 drivers with every score (FR-EXPL-01) and global importance (FR-EXPL-03). First-class MLflow flavour, Azure ML support and KServe-compatible serving; no GPU needed, which fits the budget and R-7.

### Rank 2 (Alternative): CatBoost
* **Model category**: Gradient-boosted decision trees (symmetric / oblivious trees, ordered boosting).
* **Why alternative**:
  * **When to switch**: If high-cardinality categoricals (device model, tariff code, region or cell site) turn out to be strong signals, CatBoost's ordered target statistics encode them without target leakage and often beat LightGBM by 0.5–1.5 AUC points. It also tends to need less tuning and is robust to overfitting on noisy data.
  * **Trade-off versus Rank 1**: Training is slower (about 2–5× on CPU) and the model artefact is larger. Inference is still very fast (symmetric trees). TreeSHAP is supported. Run it as a challenger in the same experiment harness and pick by out-of-time PR-AUC. XGBoost is an equivalent third GBDT option if the team already standardises on it.

### Rank 3 (Baseline): Logistic Regression scorecard (weight-of-evidence encoded)
* **Model category**: Generalised linear model with WoE binning and L2 regularisation.
* **Purpose**:
  * Sets the **performance floor**. If LightGBM can't clearly beat it on out-of-time data, suspect leakage or label problems.
  * Validates the pipeline end to end (feature store → training → registry → serving) quickly.
  * Gives a **fully transparent fallback** if governance (Q-4) or the DPO requires a natively interpretable model. Its coefficients turn directly into business-language reasons.
  * Typical expected ROC-AUC is about 0.78–0.84.

**Candidates evaluated and not shortlisted**: Random Forest (slower inference, larger artefacts, usually 1–3 AUC points below GBDTs at this scale); SVM (doesn't scale to tens of millions of rows and isn't natively probabilistic); KNN (slow inference at 18 million customers); Naïve Bayes (independence assumption badly violated by correlated usage features); TabNet / FT-Transformer (GPU-dependent, no reliable gain on tabular data, weaker explanations).

---

## 8. Algorithm Comparison Table

| Evaluation Dimension | Rank 3 Baseline (WoE Logistic Regression) | Rank 1 Recommended (LightGBM) | Rank 2 Alternative (CatBoost) |
| :--- | :--- | :--- | :--- |
| **Business Fit** | Medium: transparent but misses interactions | **High**: accurate ranking with exact drivers | High: same as LightGBM, better with high-cardinality categoricals |
| **Data Suitability** | Medium: needs binning, imputation, capping | **High**: native missing values, mixed types, imbalance | High: native categoricals, native missing values |
| **Expected Accuracy** | ROC-AUC ≈ 0.78–0.84 | **ROC-AUC ≈ 0.86–0.92** | ROC-AUC ≈ 0.86–0.92 (±1 point vs LightGBM) |
| **Interpretability** | Native (coefficients) | High (exact TreeSHAP) | High (exact TreeSHAP) |
| **Scalability** | High | **High** (histogram, multi-threaded, distributed via SynapseML or Dask if needed) | Medium-High (slower CPU training) |
| **Training Time** | Fast (minutes) | **Fast-Moderate** (< 1 h on a down-sampled panel) | Moderate (2–5× LightGBM) |
| **Inference Latency** | < 1 ms/row | **≈ 1–5 ms/row incl. SHAP** | ≈ 1–5 ms/row incl. SHAP |
| **Computational Cost** | $ | **$** (CPU only) | $–$$ (CPU only, longer runs) |
| **Hyperparameter Complexity** | Low | Medium (num_leaves, min_data_in_leaf, learning rate, regularisation) | Low-Medium (good defaults) |
| **Production Readiness** | High | **High** (MLflow flavour, ONNX, KServe) | High (MLflow flavour, KServe custom predictor) |

> End-to-end real-time latency is dominated by the Feast online-store lookup and network hops (≈ 10–50 ms), not by the model. The 500 ms p95 budget is comfortable for all three.

---

## 9. Feature Engineering Recommendations

1. **Missing value handling**: For GBDTs, keep NaN natively and add explicit `is_missing_<group>` flags for demographics and digital activity (missingness is predictive). For the LR baseline, use median or mode imputation inside the pipeline plus missing flags. Customers with > 40% missing features are scored and flagged "low data quality" (FR-SCORE-01 acceptance criterion).
2. **Encoding**:
   * low-cardinality categoricals (contract type, payment method, plan family): native categorical support in LightGBM, one-hot for LR;
   * high-cardinality categoricals (device model, tariff, region): CatBoost ordered statistics, or **out-of-fold** target encoding for LightGBM to avoid leakage;
   * LR baseline: WoE binning.
3. **Scaling and normalisation**: Not needed for GBDTs. For LR, Yeo-Johnson or quantile transform on skewed amounts (billing, data volume) plus standard scaling.
4. **Feature selection**: Remove near-zero-variance and duplicate features, then SHAP-based pruning (drop features with negligible mean |SHAP| over several folds) or Boruta-SHAP. Target roughly 80–150 final features, enough to keep the Feast online payload small.
5. **Feature creation** (all **point-in-time** as of snapshot date *t*):
   * **Trend and velocity**: usage change over 1, 3 and 6 months (voice minutes, data GB, SMS); slope of the monthly bill; drop in digital logins.
   * **Billing stress**: late payments in the last 3 or 6 months, outstanding balance relative to average bill, bill shock (current bill ÷ 6-month mean), discount expiry within 30, 60 or 90 days.
   * **Contract lifecycle**: days to contract end, tenure, months since last plan change or device upgrade, out-of-contract flag.
   * **Service friction**: ticket count and repeat-ticket rate over the last 30 or 90 days, mean resolution time, worst CSAT, escalation flag, network-complaint category share.
   * **Engagement**: app sessions, features used, recency of last digital interaction.
   * **Marketing response**: offers received and accepted, loyalty tier, recency of last retention offer (avoids re-targeting fatigue).
   * **Ratios and interactions**: ARPU ÷ plan price, roaming share, data-overage frequency.
6. **Outlier handling**: Billing amounts capped at 6σ of the customer's own history and flagged (FR-DATA-02). Winsorise at the 1st and 99th percentiles for LR only.
7. **Class balancing**: At 18% positive, prefer **no resampling**. Use `scale_pos_weight` ≈ 4.5, or none at all with post-hoc threshold tuning on PR-AUC. If negatives are down-sampled for training speed, **re-weight or recalibrate** so probabilities stay true to the population. Avoid SMOTE: it distorts calibration and adds little for GBDTs.
8. **Data augmentation**: Not applicable to tabular churn data.
9. **Domain-specific processing**:
   * **Training panel**: monthly customer snapshots; exclude customers already churned at *t*.
   * **Point-in-time joins**: in Feast, use `event_timestamp` to guarantee no future data.
   * **Leakage guard**: features that restate the label (for example "days since last activity" approaching 90 under the inactivity definition) need careful review.
   * **Seasonality**: calendar month and holiday-period flags.
   * **Driver text**: a versioned, deterministic **feature-to-phrase lookup** for business-language drivers (FR-EXPL-02), for example `bill_shock_ratio↑` becomes "Recent bill much higher than usual".

---

## 10. Evaluation Metrics

* **Primary optimisation metric**: **PR-AUC**, because the positive class is the minority and the business acts on the top of the ranking. **ROC-AUC ≥ 0.90** is tracked as the promotion gate (FR-MLOP-03).
* **Secondary metrics**:
  * precision and recall at the operating threshold (gates ≥ 85% / ≥ 80%);
  * **precision@top-k% and lift@top-decile**, which is how Marketing actually uses the list;
  * Brier score and calibration curve (expected calibration error), because the 0–1 probability is shown to staff;
  * log-loss;
  * per-segment metrics (region, tenure band, plan) and fairness checks;
  * SHAP additivity error (≤ 1%, FR-EXPL-01);
  * p95 latency and throughput (NFR-01/02).
* **Threshold selection**: Choose the threshold by **expected value**: retained CLV × P(save) − offer cost × contacts. Costs come from Marketing (Q-2). The threshold is configurable without redeploying (NFR-10).
* **Cross-validation strategy**: **Temporal (out-of-time) validation only.** Use rolling-origin splits by snapshot month (for example train on months M−30…M−12, validate M−11…M−7, test M−6…, respecting the ~6-month label maturity), with **group-aware splitting by customer ID** so no customer appears on both sides of a split in the same period. No random K-fold: it leaks the future and inflates metrics (R-2).
* **Hyperparameter tuning framework**: **Optuna** (TPE sampler, median pruner), logged to MLflow. About 50–100 trials per retraining are affordable on CPU, with a fixed search space and a re-tune monthly rather than weekly.

---

## 11. Production Architecture & MLOps

* **Inference mode**: **Batch + real-time hybrid.**
  * *Daily batch*: an Azure ML batch pipeline scores all 18 million customers after the overnight feature refresh, writes scores, bands, top-5 SHAP drivers and the model version to ADLS and the serving store, and publishes the ranked list to the marketing platform (FR-SCORE-04).
  * *Real-time*: a KServe `InferenceService` on AKS. The CRM sends a customer ID, the service fetches online features from Feast (Redis-backed), runs LightGBM plus TreeSHAP, and returns score, band, drivers and timestamp. On timeout or error, it returns the latest batch score flagged `stale` (FR-SCORE-05). Horizontal autoscaling targets 5,000 req/s.
* **Training mode**: Offline weekly retraining (FR-MLOP-01) on the latest matured labels; Optuna re-tune monthly; full feature review quarterly.
* **Feature store**: **Feast**, with offline store on ADLS Gen2 for point-in-time training joins, online store in Redis / Azure Cache for real-time lookups. **One feature definition is shared by training, batch and real-time** (FR-DATA-04).
* **Model registry**: **MLflow Model Registry**, on Azure ML or self-hosted. Each version stores metrics, data snapshot version, feature list, parameters, SHAP explainer artefact and calibration curve (FR-MLOP-02). Promotion is **automatically blocked** unless the accuracy gates pass **and** an explainer is attached (FR-EXPL-01 acceptance criterion, BR-02).
* **Experiment tracking**: MLflow.
* **Model serving**: KServe on AKS, with a LightGBM or custom Python predictor including SHAP and a business-language driver mapper. CPU node pool only.
* **CI/CD pipeline**: **GitHub Actions**: lint and unit tests, data-validation tests (Great Expectations or Pandera), training-pipeline smoke test on a sample, model-gate checks, container build, deployment manifest update.
* **Monitoring and drift detection**:
  * **Evidently AI** for daily input-feature drift (PSI, alert > 0.2 on top features; KS-test) and score-distribution drift (FR-MON-01);
  * monthly realised precision and recall once labels mature (FR-MON-02), alerting on ≥ 3% degradation (FR-MON-03);
  * Prometheus and Grafana plus Azure Monitor for latency, error rate and throughput (FR-MON-04);
  * alerts within 5 minutes (NFR-11).
* **Deployment strategy**: **Shadow, then canary.** A new model version first scores in shadow (batch comparison of rank overlap and score drift against production). It then serves a 5–10% canary of real-time traffic, and switches over with zero failed requests (FR-MLOP-03 acceptance criterion). Rollback to the previous registry version in under 15 minutes (FR-MLOP-04). Campaign effectiveness is measured with **A/B tests and holdout control groups**, which also generate the randomised data needed for Phase 2 uplift modelling.
* **Retraining strategy**: Scheduled weekly, **plus drift-triggered** retraining when PSI or realised-performance thresholds are breached. Labels are used only once mature (≥ ~180 days old).

---

## 12. Risks and Mitigation

| # | Risk | Likelihood | Impact | Mitigation Strategy |
| :--- | :--- | :--- | :--- | :--- |
| R1 | **Accuracy gates unreachable together**: precision ≥ 85% *and* recall ≥ 80% at the same threshold, with 18% prevalence, is beyond what telecom churn models typically achieve | **High** | High | Raise in phase 1: confirm whether gates apply at one threshold, or as precision@top-decile plus recall@budgeted-volume. Propose value-based gates (lift, expected net savings). Baseline early to measure the attainable frontier. |
| R2 | **Label and feature leakage** (future data, label-restating inactivity features, random splits) | Medium | High | Feast point-in-time joins; temporal and group-aware splits; leakage review of the top SHAP features; treat a suspiciously high AUC (> 0.95) as a red flag. |
| R3 | **Label maturity lag** (~180 days) delays learning from recent behaviour | High | Medium | Train on matured labels only; use drift monitoring as the early-warning signal; consider an auxiliary short-horizon proxy label (for example 30-day termination) for faster feedback. |
| R4 | **Data and concept drift** (new tariffs, competitor offers, seasonality) | High | High | Daily PSI and KS drift checks, weekly retraining, drift-triggered retraining, monthly realised-performance tracking. |
| R5 | **Miscalibrated probabilities** after down-sampling or class weighting | Medium | Medium | Isotonic calibration on an out-of-time fold; monitor Brier score and expected calibration error; recalibrate on each retrain. |
| R6 | **Bias and fairness**: age or gender proxies drive differential treatment in offers | Medium | High | Exclude protected attributes from features; audit outcomes by segment (demographic parity, equal opportunity); model card; DPO review. |
| R7 | **GDPR and privacy**: personal data in features, scores and logs; erasure requests | Medium | High | Masking by role (FR-SEC-01), role-based access and access logging (FR-SEC-02), erasure propagated to the feature store, score history and training snapshots within 30 days (FR-SEC-03); transcripts excluded until DPO approval (Q-5). |
| R8 | **Real-time latency or availability** under 5,000 req/s peak | Low | High | CPU autoscaling, online-store caching, load tests in the non-functional test suite, stale batch-score fallback, 99.95% SLO with alerting. |
| R9 | **Offer fatigue and wasted spend** from targeting sure-to-leave or never-leaving customers | Medium | Medium | Expected-value thresholding now; Phase 2 uplift modelling to target persuadables; contact-frequency caps. |
| R10 | **Budget overrun** | Low | Medium | CPU-only training and serving; down-sampled training panel; spot or low-priority Azure ML compute for training; cost dashboards. |

---

## 13. Implementation Roadmap

| Phase | Activities | Duration |
| :--- | :--- | :--- |
| **1. Business Understanding** | Confirm churn label (BR-01) and unit of prediction (Q-3); **resolve the gate definition (R1)**; get offer costs (Q-2) for value-based thresholds; agree the promotion approver (Q-4) | 2 weeks |
| **2. Data Collection** | Ingestion from the six sources into ADLS Gen2; data contracts; Event Hubs streams for usage and digital; freshness alerts (FR-DATA-05) | 3 weeks |
| **3. Data Preparation** | Customer de-duplication and address standardisation (FR-DATA-02); label-table construction with maturity rules; quality checks (Great Expectations or Pandera) | 3 weeks |
| **4. Feature Engineering** | Point-in-time feature pipelines; Feast offline and online registration; leakage review; driver-phrase lookup | 4 weeks |
| **5. Model Selection** | WoE-LR baseline → LightGBM → CatBoost challenger on identical out-of-time splits; pick by PR-AUC, lift and calibration | 2 weeks |
| **6. Training** | Weekly training pipeline in Azure ML; isotonic calibration; MLflow logging | 2 weeks (overlaps 5) |
| **7. Hyperparameter Tuning** | Optuna search (50–100 trials) with pruning; freeze the search space | 1 week |
| **8. Evaluation** | Out-of-time test, segment and fairness audit, SHAP additivity test, threshold by expected value, model card, DPO and security review | 2 weeks |
| **9. Deployment** | KServe real-time service plus batch pipeline; GitHub Actions CI/CD; registry promotion gates; CRM sidebar integration; shadow, then canary | 3 weeks |
| **10. Monitoring** | Evidently drift jobs, Grafana dashboards, realised-performance job, alerting (≤ 5 min) | 2 weeks (overlaps 9) |
| **11. Continuous Improvement** | Campaign A/B tests and feedback loop; Phase 2 uplift and survival models; transcript features (if approved); multi-country rollout (Phase 3) | Ongoing |

**Indicative MVP timeline**: about 20–24 weeks to production with phase overlaps, followed by a pilot measuring campaign-conversion uplift (section 14 of the requirements).

---

## 14. Final Recommendation

Build the churn platform on **LightGBM** trained on point-in-time monthly customer snapshots, with **isotonic calibration** and **exact TreeSHAP** drivers translated into business language. Serve it on CPU through **KServe on AKS** for real-time CRM lookups, with an **Azure ML daily batch** for the full customer base, all backed by **Feast** and **MLflow** promotion gates. Keep **CatBoost** as a challenger and a **WoE logistic regression scorecard** as the baseline and transparent fallback. This delivers explainable, low-latency, CPU-only scoring well within the USD 600k budget. It should lift retention-campaign efficiency in the MVP, with the largest further gains expected from **Phase 2 uplift modelling**, which targets customers who can actually be saved.

---

## 15. Confidence Level

* **Confidence**: **Medium-High**
* **Reasoning**:
  * The *algorithm choice* is **high** confidence. Structured tabular data, plentiful labels, CPU-only, mandatory exact explanations and sub-second latency point clearly to GBDTs, and this is a mature, well-proven pattern for telecom churn.
  * Confidence that the *stated accuracy gates* will be met is **medium**. ROC-AUC ≥ 0.90 is plausible; simultaneous precision ≥ 85% and recall ≥ 80% at 18% prevalence is uncommon and must be validated against the baseline in phase 5.
* **Key assumptions**:
  1. Churn labels are accurate and consistent across five years (A-1). If not, accuracy targets slip.
  2. The prediction unit is the customer, not the contract or line (Q-3). Multi-line accounts may change aggregation and labels.
  3. A 4-hour batch window (A-3) and CRM REST integration (A-2) are available.
  4. No call-transcript features in the MVP (A-5, Q-5).
  5. Gates can be redefined in value or lift terms if the joint precision and recall target proves unattainable (R1).
  6. Down-sampled training data (24–36 months) is representative of current behaviour after drift checks.
