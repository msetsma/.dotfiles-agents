---
name: mstack-model-eval
description: >-
  Compare LLMs, or settings of one LLM, on the user's own work: a scored and costed trial
  against the current setup, or a plain side-by-side of outputs from several providers.
  Finds every lever the environment offers (providers, models, effort levels, token caps,
  per-stage splits), agrees with the user what matters, plans, runs, captures and reports.
  Use when the user asks which model to use, whether a dearer or cheaper model is worth
  it, to trial, benchmark or evaluate models, or to see models' outputs side by side.
  Not for building an eval set from nothing, and not for changing the default model.
---

# Model eval

A loose frame for comparing models. The project and the user's answers narrow it. Assume nothing about what "better" means: cost, quality, speed and a verdict are each optional.

**Ask with choices, not open questions.** Wherever this skill says to ask, use the harness's own question prompt if it has one: the tool that shows the user a short list of options to pick from. Put your recommended option first, give each option one line on what it means, and batch related questions into one prompt. If the harness has no such tool, ask in plain text with lettered options. Ask only what the project cannot tell you.

**Stop for approval before any paid call**, unless the user said to run unattended. An unattended run still needs a spend cap from the user.

**Never change a default model or setting.** The skill ends with a report; the user decides.

## 1. Read the situation

Find, without asking:

- **Call sites.** Where the code or the tool calls an LLM, and with which model and settings (effort, token cap, temperature, route, structured output).
- **Stages.** Whether there are several calls with different jobs, so one stage could take a different model from the rest.
- **A measure.** An eval script, a golden key, a scored test suite, or nothing.
- **A reference.** The current setup, if there is one. A user comparing four providers in a chat tool has none.

## 2. Find the levers

List what the environment can actually reach, from its config, its CLI or its API, never from memory:

- **Providers and models**: every deployed or enabled model, by its exact id.
- **Settings each model accepts**: effort levels, token caps, routes, structured output. A setting a model rejects is not a lever.
- **Per-stage splits**, where step 1 found stages.
- **Prices**, looked up now, only if cost is in scope.

Pick candidates near the reference: a tier up, a tier down, the same model at other effort levels, and the nearest model of each other provider. With no reference, the candidates are the models the user named, or all that are reachable. Write down each model left out and why.

## 3. Agree what matters

Ask, in one prompt:

- **Dimensions** (several may be picked): quality by the project's measure, cost, speed, failures and retries, outputs side by side.
- **Inputs**: the project's eval set, a sample the user names, or prompts they give now.
- **Judging**, only when there is no measure and the user wants more than reading the outputs: offer to judge by a rubric. Draft the rubric, show it and get it approved before it scores anything. Say that a judge model is itself a candidate if it is on the list.
- **Budget**, only if calls cost the user money: a cap per arm and in total.

## 4. Plan, then stop

Write the plan in chat:

- **Arms.** One lever changes per arm, so a difference has one cause. The reference is an arm, run fresh under the same conditions as the others.
- **Samples.** At least two per arm where a score is quoted, so there is a spread. A side-by-side needs one.
- **What is captured**, and where (step 5).
- **Estimated spend and time**, when cost is in scope.
- **What this plan cannot show**: one dataset, a dataset the system was tuned on, a judge that is also a candidate.

Then stop and ask for approval.

## 5. Smoke test, run, capture

- **Smoke test first.** Send one small input through every candidate. It finds a rejected setting, a wrong route or a broken schema for cents.
- **Fresh calls only.** A cached answer replayed is not a measurement.
- **Check your own limits.** A low score with cut-off or timed-out calls measures your token cap or timeout, not the model. Fix the limit and rerun that arm.
- **Capture everything** in one run folder, where the project keeps such output or in a temporary folder outside the repo: each arm's settings, raw outputs, scores, token counts, timings and errors. A comparison must be re-readable and re-scorable without buying the calls again.
- **Share the machine.** Run long arms in the background, one at a time unless the user asked for speed.

## 6. Report

Ask how to present the results: a table in chat, a visual with a table, or a report file beside the captured results.

- **With a reference**: each candidate as a change from it, such as points of quality and a multiple of cost. Mark the reference row.
- **Without one**: the outputs side by side, one input at a time, and no ranking unless the user asked for one.
- **Quote ranges**, not one sample's number.
- **Say what the numbers do not show**, in the report itself, not only in chat.
- **Recommend** only if asked, or if one candidate is better on every dimension the user picked.
