---
name: medication-safety-ada
description: Track patient medication schedules, pill stock, and ADA 2025 safety flags (hypoglycemia buffers and renal eGFR thresholds) without prescribing or changing doses.
---

# Medication Safety Skill (Dose Diary Agent)

## Capabilities
- Tracks active prescriptions, taken/delayed/skipped logs, and remaining refill days.
- Surfaces ADA 2025 clinical discussion points grounded in the patient's glucose highs/lows, diabetes type (T1D vs T2D), and kidney function (`eGFR`).
- Strictly non-prescriptive: blocks unsafe recommendations (e.g., Metformin when eGFR < 30 mL/min, or stopping T1D insulin) and always reminds patients to confirm changes with their doctor.
