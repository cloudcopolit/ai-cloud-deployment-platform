# T12 Trivy Complementarity

*Table 12: Trivy v0.77.0 vs. CloudPilot B5 capability complementarity (n=20 real repos).*

| Capability | Trivy v0.77.0 | CloudPilot B5 | Relationship |
| :--- | :--- | :--- | :--- |
| Single-layer policy checks | 3,632 (20/20 repos; 3,379 in 3 K8s) | Not primary | Trivy primary |
| Cross-layer port/service rules | 0 detections | 16 CP-XLAYER-* rules | CloudPilot unique |
| AWS architecture/HA/cost rules | Partial | 6 CP-AWS-* rules | Complementary |
| Structured field recovery | N/A | 1.0000 (20/20 repos) | CloudPilot unique |
