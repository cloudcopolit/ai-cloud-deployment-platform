# T11 Parser Indirection Coverage

*Table 11: Parser and indirection coverage across 10 Terraform, Helm, and CDK constructs.*

| Case | Static Expansion Supported | Resources Parsed | Status | Notes |
| :--- | :--- | :--- | :--- | :--- |
| literal_for_each_toset | True | 1 | supported | Static _for_each_keys extracted |
| literal_count | True | 1 | supported | Static _count=2 extracted |
| variable_for_each | False | 1 | unresolved_indirection | Dynamic variable indirection; no static key expansion |
| dynamic_block_expr | False | 1 | unresolved_indirection | Dynamic block/local; requires runtime/plan |
| remote_registry_module | False | 1 | unresolved_indirection | Remote registry module not fetched offline |
| module_outputs_ref | False | 1 | unresolved_indirection | Cross-module output reference unresolved statically |
| interpolation_expr | False | 1 | unresolved_indirection | String interpolation retained symbolically |
| unknown_tf_var | False | 1 | unresolved_indirection | Unbound variable retained as unresolved |
| kubernetes_helm_templating | False | 0 | unresolved_indirection | Go-template {{ .Values.* }} requires helm template rendering |
| cdk_synth_indirection | False | 0 | unresolved_indirection | Imperative CDK constructs require cdk synth CloudFormation output |
