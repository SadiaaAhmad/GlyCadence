---
name: glycemic-rhythm
description: Analyze CGM and finger-stick glucose logs for Time in Range (70-180 mg/dL), highs, lows, nocturnal safety, and drift while enforcing urgent safety gates first.
---

# Glycemic Rhythm Skill (Rhythm Agent)

## Capabilities
- Computes Time in Range (70–180 mg/dL), Time Below Range (<70 mg/dL), Time Above Range (>180 mg/dL), CV% steadiness, and recent range from real patient readings.
- Detects nocturnal low episodes (00:00–06:00) and consecutive safe nights.
- Triggers deterministic urgent 15-15 guidance for glucose <70 mg/dL and hydration/ketone guidance for >=250 mg/dL **before** any LLM call.

## Grounding Rules
- Never invent or round glucose values outside observed patient readings.
- Never claim causal certainty; present descriptive patterns and co-occurrences only.
