# Port & Protocol Semantics Specification

## 1. Why Port Numbers Are Not Interchangeable
A single repository frequently declares different port numbers at different architectural layers. Treating them as a single scalar causes false conflicts and misrouted load balancers. `cloudpilot_ai.ontology` defines explicit `PortKind` and `PortCategory` taxonomies:

| `PortCategory` | `PortKind` Examples | Meaning |
| :--- | :--- | :--- |
| `APP_LISTENER` | `ENV_CONFIGURED`, `APPLICATION_FALLBACK`, `APP_CONFIG`, `FRAMEWORK_DEFAULT` | Port the application binds inside its process/container |
| `DOCKERFILE_EXPOSE` | `DOCKERFILE_EXPOSE` | Documentation hint in `Dockerfile`; does **not** publish a host port |
| `CONTAINER_TARGET` | `COMPOSE_CONTAINER_TARGET`, `CONTAINER_LISTENER` | Target container port in Compose/K8s/start flags |
| `HOST_PUBLISHED` | `COMPOSE_PUBLISHED_HOST` | Host-side port binding (e.g., `8080` in `8080:8000`) |
| `SERVICE_PORT` / `TARGET_PORT` | Kubernetes `Service.port` / `targetPort` | Cluster virtual port vs pod container port |
| `LB_LISTENER` | ALB/NLB listener port | Public/internal load balancer ingress port (`80`/`443`) |
| `OUTBOUND_CLIENT` | Redis/PostgreSQL/MySQL client calls (`6379`, `5432`) | Outbound connection target; **never** an HTTP listener |

## 2. Canonical Resolution of `Delivery-Plus0/delivery-plus` Discrepancy
At commit `0d2fa8a27090beecd39d16472a1412dcf64df775`:
- `services/delivery-service`: `.env.example` sets `PORT=3009` (`ENV_CONFIGURED`), while `src/config/app-config.ts` fallback is `'3008'` (`APPLICATION_FALLBACK`).
- `services/driver-service`: `.env.example` sets `PORT=3008` (`ENV_CONFIGURED`), while `src/config/app-config.ts` fallback is `'3009'` (`APPLICATION_FALLBACK`).

**Canonical Rule for CloudPilot:** When `.env.example` explicitly configures `PORT` (`ENV_CONFIGURED`, confidence `0.75`), it supersedes the in-code fallback default (`APPLICATION_FALLBACK`, confidence `0.70`), matching `eval/labels.yaml` (`delivery-service=3009`, `driver-service=3008`). Frozen `V1`/`V2` files remain unmodified; `CloudPilot-Bench-360` uses this canonical precedence and tests cross-source conflicts explicitly in `C10`.
