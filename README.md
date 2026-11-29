# AI Research Agent

**A reproducible web-research agent for studying how planning, retrieval depth, and verification should share a limited research budget.**

[![tests](https://github.com/anupamking01/Ai-Researcher-Agent/actions/workflows/tests.yml/badge.svg)](https://github.com/anupamking01/Ai-Researcher-Agent/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> ## Research question
> **Where should an autonomous research agent spend its inference and retrieval budget: deeper retrieval, explicit planning, or verification?**

This project is an end-to-end planner/execution web-research system **and** an experimental platform for measuring evidence support, resource use, failure modes, and quality–cost trade-offs. The research branch is intentionally designed so that treatment generation, post-hoc measurement, statistical analysis, and blinded human validation are separate stages.

> **Research integrity:** the repository does not claim benchmark superiority, factuality gains, or human-quality improvements that have not been reproducibly measured. Pilot evidence, main-study infrastructure, automated evaluation, and pending human evaluation are labeled separately.

## Research status

| Component | Status |
|---|---|
| End-to-end web research agent | ✅ Implemented |
| Versioned experiment traces and provenance | ✅ Implemented |
| Token / latency / model-call / cost accounting | ✅ Implemented |
| D3 / D6 / P6 / P6V treatment variants | ✅ Implemented |
| Diagnostic pilot | ✅ Completed and documented |
| Common post-hoc claim-support evaluator | ✅ Implemented |
| Frozen 10-task paired main-study design | ✅ Implemented |
| Evaluator-only recovery without replacing treatments | ✅ Implemented |
| Frozen paired statistical analysis | ✅ Implemented; plan postdates treatment and evaluator recovery |
| Frozen automated-inference artifacts | ✅ Preserved with byte-level input/output checks; original reports/traces **not independently authenticated** |
| Secret-seeded, reproducible blinded human-evaluation packets | ✅ Implemented |
| Pre-unblinding human-rating freeze/agreement tooling | ✅ Implemented |
| Human rubric annotations | ⏳ Pending real annotators |
| Final paper-level conclusions | ⏳ Pending original-source authentication, two independent human annotators, and automated–human reconciliation |

**Statistical-plan timing:** The exact paired analysis plan was committed after the historical treatment run and common-evaluator recovery. It was frozen before the canonical Git publication, but prospective precollection statistical preregistration and outcome blinding at the freeze are **not established**. See the [source-linked chronology and offline Git audit](docs/MAIN_STUDY_ANALYSIS_FREEZE_CHRONOLOGY.md). This does not alter the frozen estimates or imply that anyone inspected outcomes before writing the plan.

**Original-source and human-validation gates:** As of 23 November 2026, the historical treatment and evaluator-recovery Actions artifact inventories have no accessible original files for independently authenticating the 40 report/trace pairs. This is an access and custody gap, **not** proof the original files never existed. Authenticated blinded distribution, two eligible independent human annotators, genuine scores, agreement analysis, and automated–human reconciliation are still outstanding. When quoting automated estimates, accompany the frozen report with the [mandatory reporting cover](paper/MAIN_STUDY_REPORTING_COVER.md) or use the [qualified, noncanonical reading-copy workflow](docs/MAIN_STUDY_QUALIFIED_REPORTING.md). The five-task pilot is diagnostic, later sensitivity analyses are exploratory, and human validation is pending.

A GitHub Actions workflow or recovery job can fail even if some treatment artifacts were produced. Published CSV and retained output fingerprints check consistency of the preserved analysis artifacts; they do **not** independently establish custody of the original 40 treatment reports and traces. Workflow status alone cannot substitute for original-source authentication.

## Experimental design

The historical design specifies three stage-wise paired comparisons on the same task set. Because treatment always followed the same order within each task, these comparisons **do not isolate causal effects**:

| Variant | Planning | Scheduled browse budget | Treatment verification | Comparison |
|---|---|---:|---|---|
| **D3** | Direct | 3 | No | Retrieval baseline |
| **D6** | Direct | 6 | No | `D6 - D3`: retrieval depth |
| **P6** | Planner | 6 | No | `P6 - D6`: planning |
| **P6V** | Planner | 6 | Yes | `P6V - P6`: verification |

The study does **not** assume these variants consume equal total compute. Tokens, model calls, latency, web activity, and estimated cost are recorded so quality can be interpreted together with resource use.

## Research pipeline

```mermaid
flowchart LR
    T[Frozen research task] --> V{Treatment variant}
    V -->|D3 / D6| DIRECT[Direct retrieval]
    V -->|P6 / P6V| PLAN[LLM query planning]
    DIRECT --> WEB[Search + bounded browsing]
    PLAN --> WEB
    WEB --> EVIDENCE[Persist retrieved evidence]
    EVIDENCE --> REPORT[Generate report]
    REPORT --> VERIFY{Treatment verifier?}
    VERIFY -->|P6V| VCHECK[Claim/evidence verification]
    VERIFY -->|No| TRACE[Persist trace + usage]
    VCHECK --> TRACE
    TRACE --> COMMON[Common post-hoc support evaluator]
    COMMON --> ANALYSIS[Offline paired analysis]
    TRACE --> AUTH[Recover and independently authenticate original evidence]
    AUTH --> BLIND[Verified or first-time coordinator-secret blinded packet]
    BLIND --> HANDOFF[Independent pins and paired source-bound handoff]
    HANDOFF --> HUMAN[Eligible independent human raters]
```

This separation matters. `P6V` uses verification as part of the treatment, while a separate post-hoc support measurement is intended for every compared report. However, the historical recovery workflow specifies 37 retained evaluator records and three evaluator-only recovered cells, all in P6V (main-02, main-08, main-10). The recovery revision changed the empty-evidence input policy; the frozen summary records `zero_successful_sources` for P6V/main-10, and the 37 legacy status fields are unspecified. Thus the historical measurements do **not** establish identical evaluator policy across all 40 cells. This arm-concentrated comparability limitation is especially relevant to P6V versus P6; neither actual provider inputs nor the direction or magnitude of bias are established. See the [source-to-summary measurement partition](docs/HISTORICAL_EVALUATOR_MEASUREMENT_PARTITION.md). Do not exclude, replace or re-score the recovered cells.

## What is measured

The primary automated outcome is **strict evidence support rate**:

```text
supported claims / claims checked
```

Strict support is the historical model's judgment against retrieved evidence, **not independently established factual accuracy**. The proposed five-dimension report-level human ratings, even when genuinely collected, would not by themselves establish claim-level classification accuracy of this evaluator. See the [historical evaluator source audit](docs/HISTORICAL_COMMON_EVALUATOR_SOURCE_POLICY.md) and [mandatory reporting cover](paper/MAIN_STUDY_REPORTING_COVER.md).

Secondary measurements include broad support, unsupported/contradicted claims, successful sources, total tokens, model calls, latency, report length, and estimated treatment cost.

The frozen automated analysis reports paired task-level mean/median differences, deterministic bootstrap confidence intervals, exact sign-flip p-values, standardized paired effects when defined, and Holm adjustment across the three designated primary contrasts. The sign-flip values are assumption-dependent reference calculations, **not design-based randomization-test evidence**: the fixed treatment order provides no randomized assignment and paired-difference sign exchangeability has not been established.

Because the task set is small, the project emphasizes **effect sizes, uncertainty, paired consistency, and transparent limitations** rather than binary significance claims.

The [frozen report](paper/MAIN_STUDY_INFERENCE.md), read with its [mandatory qualification cover](paper/MAIN_STUDY_REPORTING_COVER.md), records Holm-adjusted p-values of 1.0000 for all three designated primary contrasts and paired-bootstrap 95% intervals that each span zero. **Nonsignificance is not evidence of equivalence or noninferiority.** For example, the P6V minus P6 strict-support interval is [-0.2958, 0.0792] on the rate scale (approximately -29.58 to +7.92 percentage points); the frozen calculation does not rule out substantial differences in either direction. No equivalence or noninferiority margin or test was specified in the frozen analysis plan. Neither the negative point estimates nor the descriptive cost-quality frontier establish a statistically or causally superior configuration. These are qualified automated measurements, not human-quality results.

## Human evaluation

Automated evidence-support scoring cannot fully answer whether a report is useful, complete, well sourced, well reasoned, and readable. The repository therefore includes a blinded human-evaluation workflow with five 1–5 rubric dimensions:

- correctness;
- completeness;
- source quality;
- synthesis / reasoning;
- clarity.

**Genuine-study preparation and distribution are blocked** until the original 40 trace/report pairs are recovered and independently authenticated. Start with the [historical archive recovery guide](docs/HUMAN_EVAL_ARCHIVE_RECOVERY.md) and the [source-bound preparation and release procedure](docs/HUMAN_EVAL_AUTOMATED_HANDOFF_GATE.md#procedure). Do not rerun treatments or reconstruct missing originals from the retained automated summary.

Recover an existing coordinator packet and its independently retained pin if one was prepared. If prior packet preparation, exposure, or scoring is uncertain, stop and investigate. Only after historical source authentication and documented confirmation that no prior packet or ratings existed may the coordinator prepare a first-time packet using the private create-only commands in the linked procedure. A newly computed packet pin is prospective, not a historical authentication record.

The builder creates annotator-facing blinded reports and a ratings template while keeping the treatment mapping **and shuffle seed** in coordinator-only artifacts. The previous public fixed seed permitted reconstruction of treatment identities from blind IDs; the production CLI now draws a secret seed and never prints it. This pre-annotation security correction is documented in [the blinding-seed addendum](paper/HUMAN_EVAL_BLINDING_SEED_ADDENDUM.md); the original frozen protocol file is preserved byte-for-byte for its existing provenance pins. Only the coordinator retains `manifest.json` and `blinding_key.csv` until ratings are frozen. It fails closed on duplicate treatment/task cells, missing reports, incomplete runs, unexpected variants, or an incomplete task matrix. The packet manifest also binds the exact validator source and rendering/runtime contract, so later verification rejects semantic drift rather than silently reinterpreting a published packet.

Before any report access, select eligible independent human annotators under the [frozen assignment plan](paper/HUMAN_EVAL_ASSIGNMENT_PLAN.md). Prepare both presentation orders from the same independently pinned packet and pass the [joint source-bound handoff](docs/HUMAN_EVAL_AUTOMATED_HANDOFF_GATE.md#joint-verification-before-release). Verify each actual delivery copy against its approved order-specific digest and release only the assigned bundle to its rater. Never send the coordinator directory, private key, seed, or both orders to one rater. A local builder, export, or standalone verifier PASS alone is not authorization to distribute.

Before any blinded ratings can be frozen, the coordinator must supply a
pseudonymous annotator-attestation CSV covering exactly the submitted annotator
IDs. The freeze retains and fingerprints those declarations and the independent
verifier reparses them; this records eligibility, blinding, independence, and
human-only-scoring assertions without exposing names or claiming that the
assertions have been externally authenticated.

**No human ratings are fabricated or generated by the system.** Real annotations remain pending.

See **[paper/HUMAN_EVAL_PROTOCOL.md](paper/HUMAN_EVAL_PROTOCOL.md)** for the frozen annotation procedure.

## Reproducibility map

A reviewer should be able to trace the project from question → treatment → evidence → measurement → inference:

| Artifact | Role |
|---|---|
| **[paper/RESEARCH_PROTOCOL.md](paper/RESEARCH_PROTOCOL.md)** | Research question, hypotheses, budget principles, threats to validity |
| **[paper/AI_ASSISTANCE_LOG.md](paper/AI_ASSISTANCE_LOG.md)** | Partial AI-assistance disclosure, commit evidence and outstanding independent author review |
| **[docs/MAIN_STUDY_PROTOCOL_SCOPE.md](docs/MAIN_STUDY_PROTOCOL_SCOPE.md)** | Original protocol versus realized factor coverage and human-measurement scope |
| **[paper/PILOT_RESULTS.md](paper/PILOT_RESULTS.md)** | Canonical diagnostic pilot and caveats |
| **[paper/ANALYSIS_PLAN.md](paper/ANALYSIS_PLAN.md)** | Exact paired statistical plan, committed after treatment and evaluator recovery; not prospectively precollection-preregistered |
| **[paper/MAIN_STUDY_INFERENCE.md](paper/MAIN_STUDY_INFERENCE.md)** | Unchanged historical automated inference; source report/trace custody remains unauthenticated, and reporting requires the qualification cover |
| **[paper/MAIN_STUDY_REPORTING_COVER.md](paper/MAIN_STUDY_REPORTING_COVER.md)** | Mandatory chronology, fixed-order, inference, and provenance qualifications for automated estimates |
| **[docs/MAIN_STUDY_QUALIFIED_REPORTING.md](docs/MAIN_STUDY_QUALIFIED_REPORTING.md)** | Source-checked noncanonical reading-copy procedure; historical results stay unchanged |
| **[paper/HUMAN_EVAL_PROTOCOL.md](paper/HUMAN_EVAL_PROTOCOL.md)** | Blinded human-quality evaluation; real ratings pending |
| **[docs/HUMAN_EVAL_ARCHIVE_RECOVERY.md](docs/HUMAN_EVAL_ARCHIVE_RECOVERY.md)** | Recover unchanged original evidence; independent custody required |
| **[docs/HUMAN_EVAL_AUTOMATED_HANDOFF_GATE.md](docs/HUMAN_EVAL_AUTOMATED_HANDOFF_GATE.md)** | Source-authenticated preparation, independent pins, paired handoff and delivery verification |
| **[docs/EVALUATION.md](docs/EVALUATION.md)** | End-to-end evaluation methodology |
| `logic/experiment.py` | Experiment configuration / provenance data structures |
| `scripts/run_budget_main_study.py` | Main-study orchestration |
| `scripts/summarize_budget_main_study.py` | Offline validation and aggregation |
| `scripts/analyze_main_study.py` | Paired statistical analysis |
| `scripts/build_human_eval_packet.py` | Blinded human-evaluation packet builder |
| `tests/` | Offline experiment and analysis invariants |
| `.github/workflows/` | CI and explicitly controlled research workflows |

## Core agent capabilities

Outside the experimental layer, the application supports:

- task-specific **Auto Agent** role selection;
- LLM-driven research-question decomposition;
- DuckDuckGo-based web search;
- URL tracking and deduplication;
- asynchronous source browsing;
- accumulated evidence/context across research steps;
- streamed report generation over WebSockets;
- FastAPI browser UI;
- Markdown/PDF report persistence;
- retry/failure handling and trace instrumentation.

The core implementation lives in [`logic/research_agent.py`](logic/research_agent.py), orchestration in [`logic/run.py`](logic/run.py), experiment structures in [`logic/experiment.py`](logic/experiment.py), and model access in [`logic/llm_utils.py`](logic/llm_utils.py).

For the code-level architecture, see **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

## Repository structure

```text
Ai-Researcher-Agent/
├── app.py
├── logic/
│   ├── research_agent.py
│   ├── run.py
│   ├── experiment.py
│   ├── evaluation.py
│   ├── llm_utils.py
│   └── prompts.py
├── scripts/
│   ├── run_budget_main_study.py
│   ├── summarize_budget_main_study.py
│   ├── analyze_main_study.py
│   └── build_human_eval_packet.py
├── paper/
│   ├── RESEARCH_PROTOCOL.md
│   ├── PILOT_RESULTS.md
│   ├── ANALYSIS_PLAN.md
│   └── HUMAN_EVAL_PROTOCOL.md
├── docs/
│   ├── ARCHITECTURE.md
│   └── EVALUATION.md
├── experiments/
├── tests/
├── .github/workflows/
├── requirements.txt
├── requirements-dev.txt
├── requirements-ci.lock
└── CITATION.cff
```

## Quick start

### Install

```bash
git clone https://github.com/anupamking01/Ai-Researcher-Agent.git
cd Ai-Researcher-Agent
pip install -r requirements.txt
```

Configure the model key without committing it:

```bash
export OPENAI_API_KEY="YOUR_KEY"
```

Run the application:

```bash
uvicorn app:app --reload
```

Then open `http://localhost:8000`.

## Offline verification

```bash
python -m pip install --no-deps -r requirements.txt
python -m pip install --no-deps -r requirements-ci.lock
python -m pip check
python -m pytest -q
```

The ordinary unit-test suite is offline and should not call an LLM or the web.

Research analysis should be performed from persisted traces/artifacts. Treatment runs that require live web/model access are intentionally separate from ordinary CI.

## Research integrity rules

This project follows several explicit guardrails:

1. **Disclose the actual freeze chronology.** Prospective freezing is the objective, not a property to assume: the exact historical VERA automated analysis plan entered Git after treatment and evaluator recovery. Prospective precollection statistical preregistration and blinding at that freeze are not established. See the [source-linked chronology](docs/MAIN_STUDY_ANALYSIS_FREEZE_CHRONOLOGY.md).
2. **Preserve failures.** Treatment failures, zero-evidence outcomes, and infrastructure problems are retained rather than silently retried until a favorable result appears.
3. **Separate treatment from measurement.** Treatment-time verification is distinct from the common evaluator applied across variants.
4. **Account for resource differences.** More inference/tool usage is reported as cost, not disguised as an equal-budget comparison.
5. **No fabricated validation.** Pending human scores stay pending.
6. **Limit the claim.** A small original live-web task set cannot establish universal superiority or state-of-the-art performance.

## Limitations and threats to validity

- Live-web retrieval can change as pages, rankings, and source availability change.
- The historical ten-task main study ran each task in fixed D3 → D6 → P6 → P6V order, not randomized/counterbalanced order; treatment identity is confounded with within-task execution time. The [read-only chronology and clock-exposure diagnostic](docs/MAIN_STUDY_EXECUTION_ORDER_VALIDITY.md) cannot correct that limitation or establish historical archive authenticity.
- Search-provider behavior can introduce systematic retrieval bias.
- LLM/provider versions may change over time.
- Automated claim-support evaluation is itself model-dependent.
- Support by retrieved evidence is not identical to external truth.
- The frozen task set is small and not a universal benchmark.
- Treatment variants may differ in total compute, making quality–cost interpretation essential.
- Human evaluation is still pending and will introduce normal annotator subjectivity even under blinding.

Generated reports should not be treated as authoritative for high-stakes decisions without independent verification.

## Demo videos

- [Live Demo 1](https://www.loom.com/share/8c2be0f1afec491d8c1399da0fb50f47?sid=2cb8877f-ddfc-479c-ae52-9a84c145cdba)
- [Live Demo 2](https://www.loom.com/share/81ebdeb4f0004f4c94164d61266a4b09?sid=a7e69af2-c251-4e5e-bc02-3393d5e252bf)

## Related work and architectural lineage

The project sits in the broader line of retrieval- and tool-augmented language-model research. Its early planner/execution framing was influenced by the open-source GPT Researcher architecture, which is explicitly acknowledged rather than presented as original lineage.

Relevant references include:

1. Yao et al., **“ReAct: Synergizing Reasoning and Acting in Language Models.”** arXiv:2210.03629, 2022.
2. Lewis et al., **“Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.”** NeurIPS 2020.
3. Wang et al., **“Plan-and-Solve Prompting: Improving Zero-Shot Chain-of-Thought Reasoning by Large Language Models.”** arXiv:2305.04091, 2023.
4. Shao et al., **“Assisting in Writing Wikipedia-like Articles From Scratch with Large Language Models (STORM).”** 2024.
5. Elovic et al., **GPT Researcher**, open-source autonomous research-agent project.

Inclusion here provides research context; it does not imply that every method in those systems is implemented by this repository.

## Citation

Citation metadata is available in [`CITATION.cff`](CITATION.cff).

## Author

**Anupam Poddar**  
Generative AI / Machine Learning Engineer  
Research interests: autonomous agents, LLM reasoning and planning, trustworthy AI, agent evaluation, multimodal AI, and efficient AI systems.

- GitHub: https://github.com/anupamking01
- LinkedIn: https://www.linkedin.com/in/anupam-king01

## License

MIT — see [`LICENSE`](LICENSE).
