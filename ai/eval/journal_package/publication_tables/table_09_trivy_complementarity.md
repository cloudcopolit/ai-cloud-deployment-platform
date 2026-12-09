# Table 09 Trivy Complementarity

*Table 9: Capability complementarity matrix comparing Trivy v0.77.0 and CloudPilot B5 on benchmark_real_v4 (n=20).*

| Capability Dimension | Trivy v0.77.0 | CloudPilot B5 | Relationship |
| :--- | :--- | :--- | :--- |
| Single-layer Dockerfile/K8s/TF policy checks | 3,632 findings (20/20 repos; 3,379 in 3 K8s repos) | Not primary | Trivy primary |
| Cross-layer app<->container<->IaC port/service checks | 0 detections | 16 CP-XLAYER-* rules | CloudPilot unique |
| AWS architecture/HA/cost heuristics | Partial (IAM/SG only) | 6 CP-AWS-* rules | Complementary |
| Structured service/port/abstention recovery | Not supported | 1.0000 (20/20 repos) | CloudPilot unique |
