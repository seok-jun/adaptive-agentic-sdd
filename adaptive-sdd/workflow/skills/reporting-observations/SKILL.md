---
name: reporting-observations
description: Collect selected workflow attempts from existing evidence and generate a scoped Markdown report or offline HTML dashboard for a requested methodology review.
---

# Report workflow observations

Use the project's selected workflow and the [observation procedure](../../process/observations.md). On a human request for re-review, select completed work using its completion evidence, then check its summary and direct sources. Read the revision, span and comparison conditions from existing evidence. Expose missing sources, unmeasured stages and coverage limits in the response or authorized report. Routine work gains no extra recording step.

For each evidenced stage attempt, extract one row using the schema below. Obtain aliases from the project and keep their mapping to evidence in its authorized location. Use only shareable aliases, even for revisions and sources. Exclude messages, raw logs, identifiers of people or products and private tracker references. Take reported total tokens and elapsed wall time only from evidence covering that attempt. Omit unavailable measures; include a measured zero. Use distinct stable IDs for separate attempts including retries. An attempt ending in failure remains in scope after a later success. Record an unconfirmed result only when the attempt itself is evidenced. Multiple findings in one attempt do not create additional attempts.

## Input and commands

Input is a UTF-8 JSON array. Each row requires seven strings. The attempt ID is unique across the selected inputs; task and source identify the work and evidence, revision identifies the workflow version, stage is the project-defined phase, and result is passed, failed or unconfirmed. Aliases are 1–80 ASCII letters, digits, dots or hyphens and begin with a letter or digit. Optional elapsed_ms and total_tokens are non-negative integers. Use consistent stage labels, measurement definitions and alias mappings across merged inputs. This synthetic row illustrates the format.

Set scope to ordinary for operational use, partial for partial application, replay for replayed work, or synthetic for a synthetic evaluation. Reports separate these scopes. If one row cannot faithfully represent its span, omit it and disclose the limitation. For actual findings include an optional findings array. Reuse a problem alias within its task. The attempt stage identifies detection. Include origin together with its evidence alias basis only when directly verified, e.g. `{"problem":"gap-a","origin":"plan","basis":"evidence-b"}`. Repeated findings share a row per scope, revision, task and problem. The panel marks conflicting or unconfirmed origins. Omitted findings do not establish a defect-free run.

~~~json
[{"id":"attempt-1","task":"task-a","source":"evidence-a","revision":"rev-a","stage":"verify","scope":"synthetic","result":"failed","elapsed_ms":1250}]
~~~

Use Python 3.8+ and [the bundled script](scripts/observe.py). The examples run from the skill folder. Substitute project-authorized input and new output paths. A project can export rows from its existing tracker, file or database; it chooses storage, retention, access and publication. No service or database setup is needed. For analysis-only work, pass an existing export or stream it with input `-` and omit `--output` for stdout. Do not create files or write to a tracker under analysis-only authority.

~~~sh
python -B scripts/observe.py collect selected.json --output snapshot.json
python -B scripts/observe.py report snapshot.json --format markdown --output report.md
python -B scripts/observe.py report snapshot.json --format html --output dashboard.html
~~~

Collect accepts multiple exports, deduplicates identical attempt IDs and rejects conflicting rows. Use the same frozen snapshot for both outputs and compare their input digests. Open the HTML locally. Each revision/stage row reports selected attempts by result and measured sums with coverage. An empty selection supplies no evidence of effectiveness. Differences in stage mix, measurement scope and selection limit comparisons.

## Next judgment

Use the source index to check earlier dispositions, recurring problems and evidence for each proposed action. Apply the locally adopted methodology's “Using observations for the next judgment” procedure. Present keep support, adjust within scope, separate change candidate or insufficient data with its owner, evidence and limitations. Counts alone cannot establish a cause. Reuse a prior disposition when its evidence, rules and dependencies still hold. Creating or publishing a candidate follows the project's existing authority and confirmation rules. A reporting request alone authorizes neither policy changes nor external publication.

## Explore the dashboard

Revision, stage, scope and task filters apply to every tab. Select an attempt count in the overview to inspect evidence. Count a unique problem once per detection stage and once overall for origin, marking conflicting evidence. Expand recurring problems to inspect individual detections and confirmed resolutions. Only explicitly classified patterns are grouped across tasks. In a retry chain, predecessors outside the filter are marked as context. Filters do not restrict access to embedded data; sharing requires permission for the entire snapshot.

Supply these optional fields only from direct evidence. Identifiers use the same alias rules.

| Field | Meaning |
| --- | --- |
| retry_of, rework_of, retry_reason | Immediate predecessor attempt ID, attempt ID that triggered rework, and reason alias respectively. Link within the same task and scope. Repeated stages or a pass following a failure do not establish a link. |
| findings[].pattern | A consistently defined problem category across tasks. Retain problem for each task-specific finding. |
| resolves | Array of references with attempt and problem identifying the detection. Include only on evidenced resolution; the current attempt's source is its evidence. |
| case_id | A shared case alias on the **initial assessment** of equivalent inputs, criteria and measurement conditions. Omit when equivalence is unknown. Retries are excluded from revision comparisons. |
| request_type, model, support, change_ref | Request type, model with consistent provenance, applied support, and revision change evidence alias. |
| input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens | Independently reported nonnegative integers. Compare consistent definitions. Overlapping counters cannot reconstruct total tokens. |
| support_result | Outcome alias for a selected support. The denominator covers only attempts selecting that support at the same stage, revision and scope. Missing outcomes remain unmeasured. |
| cost_microusd | Nonnegative integer millionths of one US dollar reported for this attempt. Aggregate only consistent billing definitions. Keep estimates and billed charges separate. |

Leave both revisions in the filter to compare matched cases within the same task, stage and scope. Only a unique confirmed result on each side yields a change. A difference alone cannot establish a methodology effect. Markdown is a frozen summary; the offline HTML provides filtering and tracing.

To reproduce the example, use the [synthetic input](examples/analysis.json) as selected.json in the collect command above. Filter to r1 and verify, then expand the predecessors of run-04 in Retries.
