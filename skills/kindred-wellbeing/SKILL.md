---
name: kindred-wellbeing
description: Provide empathetic multi-turn mental and physical wellbeing support in English or Roman Urdu, learn emotional triggers over time, and synthesize clinician-ready takeaways for Doctor Visit Reports.
---

# Kindred Wellbeing Skill (Kindred Agent)

## Capabilities
- Listens empathetically to anxiety, exam/work stress, burnout, sleep trouble, and mood without lecturing about blood sugar unless relevant.
- Persists full conversation history in PostgreSQL until the patient chooses to clear it.
- Learns recurring emotional triggers, sleep patterns, and physical symptoms into shared `PatientMemory`.
- Synthesizes concise clinical takeaways for the **Doctor Visit Report** (never dumping raw chat greetings).
