# T01 Dataset Composition

*Table 1: Dataset and split composition with verified zero dev/test family overlap.*

| Dataset / Split | n | Families / Strata | Test Overlap | Mode |
| :--- | :--- | :--- | :--- | :--- |
| Bench-360 (development) | 90 | 20 families | 0 | Offline / dev |
| Bench-360 (validation) | 90 | 20 families | 0 | Offline / val |
| Bench-360 (test, locked) | 180 | 30 families (18/cat) | N/A | Offline + Live |
| Real-World Held-Out V4 | 20 | 7 strata | 0 | Live + Block Audit |
| Adversarial GroundingGate | 52 | 10 adv + 3 valid cats | N/A | Deterministic Gate |
