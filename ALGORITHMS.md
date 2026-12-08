# ALGORITHMS.md — Mathematical & Analytical Specifications

All algorithms in SABEI STUDIO v1.0 (`sabei_studio/services/`) are transparent, deterministic, free (`$0`), and verified against hand-calculated unit tests.

## Non-Negotiable Analytical Guardrails
1. **Mandatory Legal Safety Precedence:** Legal verification (`requires_legal_review`, **ဂရန်** spelling validation) is enforced as a **separate mandatory approval gate**. High engagement, MCDA, or TOPSIS scores can **never** override legal verification.
2. **Missing Data Never Becomes Zero:** Unavailable metrics (`views`, `reach`, `shares`, `watch_time`) remain `None` in SQLite/JSON and are excluded from denominators rather than coerced to `0`.
3. **Incompatible Denominators Stay Separate:** Engagement by Views and Engagement by Reach are computed and displayed independently.
4. **No Causal Overclaiming:** Observational analytics and forecasts are explicitly labeled as historical trends, never guaranteed future outcomes.

---

## 1. Multi-Criteria Decision Analysis (MCDA)
**Source:** `sabei_studio/services/decision_engine.py` (`score_mcda_single`)
- **Default Weights (Validated to Sum to 100%):** Historical Performance (`25%`), Current Relevance (`25%`), Content Originality (`15%`), Business Relevance (`15%`), Audience Interest (`10%`), Production Feasibility (`5%`), Content Freshness (`5%`).
- **Missing-Data Neutral Anchor ($\alpha = 50.0$):**
  $$U_{\text{MCDA}} = \sum_{j \in K} \frac{w_j}{100} x_j + \sum_{j \in U} \frac{w_j}{100} \cdot 50.0, \qquad C = \sum_{j \in K} w_j$$
- **Hand-Verified Test Case (`tests/test_similarity_decisions_ai_media.py`):**
  - Complete vector `[80, 90, 100, 80, 70, 60, 100]` → **`84.50`** ($C = 100\%$).
  - Missing Historical (`25%`) & Audience (`10%`) → Known sum `57.5 + 0.35(50) =` **`75.00`** ($C = 65\%$).

## 2. TOPSIS
**Source:** `sabei_studio/services/decision_engine.py` (`compute_topsis_ranking`)
- Vector normalization ($r_{ij} = x_{ij} / \sqrt{\sum_i x_{ij}^2}$, safe zero-norm handling), weighted normalized matrix $v_{ij} = \tilde{w}_j r_{ij}$, Benefit/Cost separation for $A^+$ and $A^-$, Euclidean distances $S_i^+, S_i^-$, and relative closeness $C_i^* = S_i^- / (S_i^+ + S_i^-)$ (neutral `0.5` when identical alternatives produce $S_i^+ + S_i^- = 0$).
- **Hand-Verified Test Case:** `[[90, 30], [60, 60], [30, 90]]` (Benefit `60%`, Cost `40%`) → `C* = [1.0000, 0.5000, 0.0000]`.

## 3. Pareto Efficiency Frontier & Category Pareto Chart
**Source:** `sabei_studio/services/decision_engine.py` (`compute_pareto_frontier`, `compute_category_pareto_chart`)
- Alternative $A$ strictly dominates $B$ iff $A$ has known values everywhere $B$ does, is $\ge B$ ($\le B$ for cost) on all comparable dimensions, and strictly better on at least one dimension.
- Category Pareto Chart sorts content categories descending by measured outcome and computes individual & cumulative `%` shares.

## 4. Calendar Optimization (Exact 0/1 Knapsack DP + Constraints)
**Source:** `sabei_studio/services/decision_engine.py` (`optimize_calendar_knapsack`)
- Scales utilities by `100` to exact integers and solves bounded 0/1 Knapsack DP maximizing total utility under time budget $W$ and target post count $K$, excluding unverified legally sensitive drafts (`exclude_unverified_legal=True`).
- When category-diversity or platform-balance constraints apply (or workload exceeds exact DP envelope), switches to `constraint_guided_knapsack_heuristic` and sets `is_approximate = True` explicitly.
- **Unit-Tested Proof:** Budget `60` min with `A(40m, u=60)`, `B(30m, u=42)`, `C(30m, u=42)` → Exact DP selects `B + C` (`84.0`) over greedy `A` (`60.0`).

## 5. Burmese Content Similarity Engine
**Source:** `sabei_studio/services/similarity_engine.py`
- NFC Unicode normalization + zero-width cleanup + conservative Zawgyi heuristic detection (`detect_possible_zawgyi`).
- Exact normalized caption SHA-256 hash.
- Character N-gram (`3..5`) TF-IDF cosine similarity (`TfidfVectorizer(analyzer="char", ngram_range=(3, 5))`) — works natively on Myanmar script without English whitespace assumptions.
- RapidFuzz blended fuzzy ratio (`ratio`, `token_set_ratio`, `partial_ratio`).
- Cryptographic SHA-256 + 64-bit perceptual dHash for images.
- Exponential time-decay (`0.55 + 0.45 * exp(-age / (1.5 * cooldown))`) with legal-update override (`1.0`).

## 6. Analytics, Posting Time Optimization, Forecasting & Experiments
**Source:** `sabei_studio/services/analytics_engine.py`
- **Posting Time Optimization (Asia/Yangon):** Prefers comparable observation windows (`first_24h`, `first_72h`, `first_7d`) over mixed lifetime counts; applies **Empirical Bayes partial pooling** ($\hat{\mu}_w = (\sum y + \lambda \bar{y}) / (n_w + \lambda)$, $\lambda = 3.0$) plus 400-sample bootstrap 95% CIs. Flags `experimental` until $n_w \ge 3$ and total $N \ge 6$.
- **Forecasting & Clustering:** Chronological 70/30 holdout validation (zero future leakage) with Ridge regression (`alpha=5.0`), EWMA (`alpha=0.35`), IQR outlier detection, and exploratory K-Means + DBSCAN (cosine metric, preserving noise counts).
- **Experiments:** Descriptive mean/median/IQR always shown; non-parametric two-sided Mann-Whitney U test runs only when both variants have $n \ge 5$.
