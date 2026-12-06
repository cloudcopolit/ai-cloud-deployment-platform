# Table 01 Dataset Composition

*Table 1: Dataset and benchmark composition with verified zero train/test family overlap.*

| Dataset / Split | Cases / Repos | Project Families / Strata | Overlap with Test | Primary Purpose |
| :--- | :--- | :--- | :--- | :--- |
| CloudPilot-Bench-360 (development) | 90 | 20 families | 0 | Rule & prompt development |
| CloudPilot-Bench-360 (validation) | 90 | 20 families | 0 | Threshold & policy tuning |
| CloudPilot-Bench-360 (test, locked) | 180 | 30 families (18 per C1-C10) | N/A | Controlled offline & live evaluation |
| Real-World Held-Out V4 | 20 | 7 strata (Compose, Celery, TF, K8s, CFN, CDK, ECS) | 0 | Held-out OSS architecture recovery & Trivy complementarity |
| Adversarial GroundingGate Suite | 32 | 10 categories (24 adversarial + 8 valid) | N/A | Causal GroundingGate stress test |
