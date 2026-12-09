# Table 11 Threats To Validity

*Table 11: Threats to validity and mitigation status.*

| Threat Category | Specific Concern | Mitigation & Current Status |
| :--- | :--- | :--- |
| Construct Validity | Real-repo labels score structured fields, not exhaustive IaC blocks | Scoped explicitly as structured recovery + manual audit of 22 rules (Table 8) |
| Internal Validity | Free-tier Groq throttling in n=180 Trials 2-3; benign A3 runs lacked hallucinations | Separated throttled vs unthrottled trials (Table 5); added 32-case adversarial GroundingGate test (Table 6) |
| External Validity | n=30 5-arm live pilot is R=1; dynamic TF expressions/remote modules unparsed | Combined with n=180 offline + n=180 R=3 B5 + 20 real V4 repos; static TF literal for_each/count added |
| Conclusion Validity | Correlated cases within same project family | Used family-clustered bootstrap 95% CIs, paired permutation tests, and Wilson binomial CIs |
