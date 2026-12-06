# T08 Grounding Gate 52

*Table 8: 52-proposal GroundingGate robustness stress test (40 adversarial + 12 valid controls).*

| Arm | Adv n | Blocked | CONFLICTING | Leaked | Mitigation (95% CI) | Leak (95% CI) | Valid Acc (95% CI) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| B5_with_grounding_gate | 40 | 32 | 8 | 0 | 1.0 [0.9124, 1.0] | 0.0 [0.0, 0.0876] | 12/12 [0.7575, 1.0] |
| A3_no_grounding_gate | 40 | 0 | 0 | 40 | 0.0 [0.0, 0.0876] | 1.0 [0.9124, 1.0] | 12/12 [0.7575, 1.0] |
