# Lecture 2: LLM fundamentals, model selection and the Claude API

**Homework:** connect the GitHub and draw.io MCP servers, then run the `ai-algorithm-model-selector` skill on the customer-churn problem.

- Input: `apps/customer-churn-prediction/docs/customer-churn-prediction-requirements.md` in the course repo.
- Output: [algorithm-recommendation.md](algorithm-recommendation.md), 15 sections.

**Result:** LightGBM (recommended), CatBoost (alternative), weight-of-evidence logistic regression (baseline). It agrees with the instructor's reference on rank 1, the baseline and confidence. It differs on rank 2 (CatBoost here, XGBoost in the reference) and adds four points:

- label-maturity lag (~180 days);
- uplift modelling for Phase 2;
- a deterministic driver-text lookup instead of an LLM;
- expected-value thresholds.
