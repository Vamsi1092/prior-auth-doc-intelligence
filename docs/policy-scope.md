# Demo policy: DHP-RAD-014 v1, Outpatient Knee MRI Documentation Policy

> **Fictional.** "Demo Health Plan" does not exist. These criteria were written for a portfolio demo and do not represent any real insurer's requirements, or clinical guidance. The machine-readable version is [`fixtures/policies/demo_knee_mri_v1.yaml`](../fixtures/policies/demo_knee_mri_v1.yaml).

## What the policy checks

The policy checks whether an outpatient knee MRI request is **documented**. It never decides whether the MRI is medically necessary or should be approved: a person reviews every result. "Supported" means "the documents show this", never "authorized".

## §2 Pathway: non-injury persistent knee pain (supported in this version)

This section applies when the case's selected pathway is *non-injury persistent knee pain*. All five requirements must be met.

| ID | Requirement | What counts as evidence |
|---|---|---|
| NI.1 | Persistent knee symptoms are documented | A note describes **current** (ongoing) knee symptoms. A symptom that is denied ("no knee pain"), planned or only historical does not count. |
| NI.2 | Conservative treatment lasted at least 28 days | One note **states** a treatment duration of at least 28 days (for example "4 weeks of physical therapy") for treatment that is completed or ongoing. A month counts as 28 days. Durations of separate treatments are not added together, and a duration is never worked out from the gap between two notes. |
| NI.3 | The response to treatment is documented | A note says how the symptoms responded: improved, no improvement or worse. |
| NI.4 | A knee X-ray was taken within 60 days before the request | An X-ray report with an **explicit** date that is 0 to 60 days before the request date. An undated X-ray, an unreadable date, or a planned X-ray does not count. |
| NI.5 | The side matches the order | Notes about the knee (symptoms, examination, imaging) refer to the same side as the order. A note about the other knee makes this requirement *conflicting* until a person resolves it. |

## §3 Pathway: acute knee injury (not supported in this version)

This pathway is part of the policy's structure, but this version of the application does not analyse it. Selecting it blocks the analysis with a clear message. When the non-injury pathway is selected, this section is *not applicable*.

| ID | Requirement |
|---|---|
| AI.1 | The knee injury is documented |

## How results are reported

Each requirement gets one of six statuses, always shown as an icon **and** a word:

| Status | Meaning |
|---|---|
| Supported | Validated documentation supports the requirement, and the finding cites it. |
| Insufficient | Related documentation exists but does not establish every element (for example, treatment with no stated duration). |
| Not found | Nothing related was found in the documents that were processed. This does **not** mean the event did not happen. |
| Conflicting | The documents disagree in a way that matters (for example, left and right knee). |
| Needs review | Something prevents a reliable answer: an unclear date or time frame, an unknown pathway or side, or a document that could not be read. |
| Not applicable | The requirement belongs to a pathway that is confirmed not to apply. An *unknown* pathway is never "not applicable"; it is "needs review". |

Groups follow fixed rules: an "all" group is supported only when every applicable part is; otherwise the most serious status wins, in the order conflicting, needs review, not found, insufficient.

When a document in the packet could not be read, "not found" and "insufficient" become "needs review", and the unreadable files are named, because the missing evidence might be in them.

For every gap the reviewer sees a **documentation question**, for example: "Is there an existing note documenting the dates or duration of the conservative treatment?" The questions ask about existing records only. They never ask anyone to document something that did not happen.
