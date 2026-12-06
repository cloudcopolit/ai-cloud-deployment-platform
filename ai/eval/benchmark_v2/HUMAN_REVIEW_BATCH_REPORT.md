# Benchmark v2 — Consolidated Human Review Report

Cases found: **18**

> This report is evidence gathering only. It does not approve or modify annotations.

## Summary

| Case | Repository | Commit | SHA check | Draft labels | Status |
|---|---|---|---|---|---|
| V2-REAL-001 | `dockersamples/example-voting-app` | `63e9150ca1` | PASS | type=worker; port=None; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-002 | `mdn/beginner-html-site` | `6cf801f2ce` | PASS | type=static_site; port=None; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-003 | `mdn/todo-react` | `d28218cfb3` | PASS | type=static_site; port=None; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-004 | `spring-projects/spring-petclinic` | `500158f732` | PASS | type=http; port=8080; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-005 | `vercel/commerce` | `f7521d57d2` | PASS | type=http; port=3000; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=None; port=None; LLM=False; action=skip | `draft_pending_human_review` |
| V2-REAL-006-01 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3000; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-02 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3001; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-03 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3002; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-04 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3003; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-05 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3004; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-06 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3005; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-07 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3006; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-08 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3007; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-09 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3008; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-10 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3009; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-11 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3010; LLM=False; action=accept_deterministic | `draft_pending_human_review` |
| V2-REAL-006-12 | `Delivery-Plus0/delivery-plus` | `0d2fa8a270` | PASS | type=http; port=3011; LLM=False; action=accept_deterministic | `draft_pending_human_review` |

## Detailed case review

### V2-REAL-001 — dockersamples/example-voting-app

- **Pinned SHA:** `63e9150ca17af4ed05880d4245e486481f73fcb4`
- **Actual SHA:** `63e9150ca17af4ed05880d4245e486481f73fcb4`
- **SHA match:** PASS
- **Service path:** `worker`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "worker",
  "port": "not_applicable",
  "port_value": null,
  "port_evidence_kind": [
    "not_applicable"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** The project is an executable background worker that consumes Redis messages and updates the database; the inspected entry point does not establish an inbound application listener.
- **Annotator notes:** System.Net/Sockets imports alone are not evidence of an inbound listener. Port not applicable means no inbound application listener is established for this worker case.

#### Existing evidence

**worker/Worker.csproj — lines 1–5**
- Supports: `service_type`
```text
1: <Project Sdk="Microsoft.NET.Sdk">
2: 
3:   <PropertyGroup>
4:     <OutputType>Exe</OutputType>
5:     <TargetFramework>net7.0</TargetFramework>
```

**worker/Dockerfile — lines 25–28**
- Supports: `deployment_role`
```text
25: FROM mcr.microsoft.com/dotnet/runtime:7.0
26: WORKDIR /app
27: COPY --from=build /app .
28: ENTRYPOINT ["dotnet", "Worker.dll"]
```

**worker/Program.cs — lines 15–21**
- Supports: `deployment_role`
```text
15:         public static int Main(string[] args)
16:         {
17:             try
18:             {
19:                 var pgsql = OpenDbConnection("Server=db;Username=postgres;Password=postgres;");
20:                 var redisConn = OpenRedisConnection("redis");
21:                 var redis = redisConn.GetDatabase();
```

**worker/Program.cs — lines 40–60**
- Supports: `deployment_role`
```text
40:                     string json = redis.ListLeftPopAsync("votes").Result;
41:                     if (json != null)
42:                     {
43:                         var vote = JsonConvert.DeserializeAnonymousType(json, definition);
44:                         Console.WriteLine($"Processing vote for '{vote.vote}' by '{vote.voter_id}'");
45:                         // Reconnect DB if down
46:                         if (!pgsql.State.Equals(System.Data.ConnectionState.Open))
47:                         {
48:                             Console.WriteLine("Reconnecting DB");
49:                             pgsql = OpenDbConnection("Server=db;Username=postgres;Password=postgres;");
50:                         }
51:                         else
52:                         { // Normal +1 vote requested
53:                             UpdateVote(pgsql, vote.voter_id, vote.vote);
54:                         }
55:                     }
56:                     else
57:                     {
58:                         keepAliveCommand.ExecuteNonQuery();
59:                     }
60:                 }
```

#### Automated source search

```text
[NO MATCHES FOUND BY SEARCH PATTERN]
```

---

### V2-REAL-002 — mdn/beginner-html-site

- **Pinned SHA:** `6cf801f2ce32e60e3be46038b85f0ee5f9dd0ef9`
- **Actual SHA:** `6cf801f2ce32e60e3be46038b85f0ee5f9dd0ef9`
- **SHA match:** PASS
- **Service path:** `.`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "static_site",
  "port": "not_applicable",
  "port_value": null,
  "port_evidence_kind": [
    "not_applicable"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** The pinned repository evidence is a static HTML page with no application runtime or listener configuration in the inspected entry page.
- **Annotator notes:** Hosting infrastructure may expose a network port; this annotation concerns an application listener defined by the repository.

#### Existing evidence

**index.html — lines 1–25**
- Supports: `service_type`
```text
1: <!DOCTYPE html>
2: <html>
3:   <head>
4:     <meta charset="utf-8">
5:     <title>My test page</title>
6:     <meta name="viewport" content="width=device-width, initial-scale=1" />
7:   </head>
8:   <body>
9:     <h1>Mozilla is cool</h1>
10:     <img src="images/firefox-icon.png" alt="The Firefox logo: a flaming fox surrounding the Earth.">
11: 
12:     <p>At Mozilla, we’re a global community of</p>
13: 
14:     <ul> <!-- changed to list in the tutorial -->
15:       <li>technologists</li>
16:       <li>thinkers</li>
17:       <li>builders</li>
18:     </ul>
19: 
20:     <p>working together to keep the Internet alive and accessible, so people worldwide can be informed contributors and creators of the Web. 
21:       We believe this act of human collaboration across an open platform is essential to individual growth and our collective future.</p>
22: 
23:     <p>Read the <a href="https://www.mozilla.org/en-US/about/manifesto/">Mozilla Manifesto</a> 
24:       to learn even more about the values and principles that guide the pursuit of our mission.</p>
25:   </body>
```

#### Automated source search

```text
[NO MATCHES FOUND BY SEARCH PATTERN]
```

---

### V2-REAL-003 — mdn/todo-react

- **Pinned SHA:** `d28218cfb353d474c0cb51b495325db6eb908622`
- **Actual SHA:** `d28218cfb353d474c0cb51b495325db6eb908622`
- **SHA match:** PASS
- **Service path:** `.`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "static_site",
  "port": "not_applicable",
  "port_value": null,
  "port_evidence_kind": [
    "not_applicable"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** The repository defines a Vite static build and a GitHub Pages homepage/base path. The explicit port 3000 is for the development server only, not the deployed static site.
- **Annotator notes:** Do not annotate Vite's development port as the production site's listener port.

#### Existing evidence

**package.json — lines 5–11**
- Supports: `deployment_role`
```text
5:   "homepage": "https://mdn.github.io/todo-react/",
6:   "type": "module",
7:   "scripts": {
8:     "dev": "vite --port 3000 --open",
9:     "build": "vite build",
10:     "lint": "eslint . --ext js,jsx --report-unused-disable-directives --max-warnings 0",
11:     "preview": "vite preview"
```

**package.json — lines 26–26**
- Supports: `service_type`
```text
26:     "vite": "5.4.21"
```

**vite.config.js — lines 5–8**
- Supports: `deployment_role`
```text
5: export default defineConfig({
6:   plugins: [react()],
7:   base: "https://mdn.github.io/todo-react/"
8: })
```

#### Automated source search

```text
package.json:8: "dev": "vite --port 3000 --open",
```

---

### V2-REAL-004 — spring-projects/spring-petclinic

- **Pinned SHA:** `500158f732419217507c7656904b8e6aa1bcc0d6`
- **Actual SHA:** `500158f732419217507c7656904b8e6aa1bcc0d6`
- **SHA match:** PASS
- **Service path:** `.`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 8080,
  "port_evidence_kind": [
    "framework_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** Spring Boot WebMVC application with no server.port override in the inspected application properties; 8080 is the Spring Boot framework default.
- **Annotator notes:** Framework-default value must be checked against the official documentation for the pinned Spring Boot version before promotion from draft. Repository evidence establishes framework and absence of a visible override, not the numeric default itself.

#### Existing evidence

**pom.xml — lines 5–9**
- Supports: `service_type`
```text
5:   <parent>
6:     <groupId>org.springframework.boot</groupId>
7:     <artifactId>spring-boot-starter-parent</artifactId>
8:     <version>4.1.0</version>
9:   </parent>
```

**pom.xml — lines 61–65**
- Supports: `service_type`
```text
61:     </dependency>
62:     <dependency>
63:       <groupId>org.springframework.boot</groupId>
64:       <artifactId>spring-boot-starter-webmvc</artifactId>
65:     </dependency>
```

**src/main/resources/application.properties — lines 1–29**
- Supports: `port`
```text
1: # database init, supports mysql too
2: database=h2
3: spring.sql.init.schema-locations=classpath*:db/${database}/schema.sql
4: spring.sql.init.data-locations=classpath*:db/${database}/data.sql
5: 
6: # Web
7: spring.thymeleaf.mode=HTML
8: 
9: # JPA
10: spring.jpa.hibernate.ddl-auto=none
11: spring.jpa.open-in-view=false
12: spring.jpa.hibernate.naming.physical-strategy=org.hibernate.boot.model.naming.PhysicalNamingStrategySnakeCaseImpl
13: spring.jpa.properties.hibernate.default_batch_fetch_size=16
14: 
15: # Internationalization
16: spring.messages.basename=messages/messages
17: 
18: # Actuator
19: # Expose all actuator endpoints for monitoring and management purposes
20: # Don't do this in production, only for development and testing
21: management.endpoints.web.exposure.include=*
22: 
23: # Logging
24: logging.level.org.springframework=INFO
25: # logging.level.org.springframework.web=DEBUG
26: # logging.level.org.springframework.context.annotation=TRACE
27: 
28: # Maximum time static resources should be cached
29: spring.web.resources.cache.cachecontrol.max-age=12h
```

**src/main/java/org/springframework/samples/petclinic/PetClinicApplication.java — lines 28–34**
- Supports: `deployment_role`
```text
28: @SpringBootApplication
29: @ImportRuntimeHints(PetClinicRuntimeHints.class)
30: public class PetClinicApplication {
31: 
32: 	public static void main(String[] args) {
33: 		SpringApplication.run(PetClinicApplication.class, args);
34: 	}
```

#### Automated source search

```text
docker-compose.yml:4: ports:
docker-compose.yml:16: ports:
README.md:65: gets populated at startup with data. The h2 console is exposed at `http://localhost:8080/h2-console`,
k8s/db.yml:11: port: "5432"
k8s/db.yml:22: ports:
k8s/db.yml:23: - port: 5432
k8s/db.yml:62: ports:
k8s/db.yml:63: - containerPort: 5432
k8s/db.yml:67: port: postgresql
k8s/db.yml:70: port: postgresql
k8s/db.yml:73: port: postgresql
k8s/petclinic.yml:8: ports:
k8s/petclinic.yml:9: - port: 80
k8s/petclinic.yml:10: targetPort: 8080
k8s/petclinic.yml:44: ports:
k8s/petclinic.yml:46: containerPort: 8080
k8s/petclinic.yml:50: port: http
k8s/petclinic.yml:54: port: http
src/main/resources/application.properties:19: # Expose all actuator endpoints for monitoring and management purposes
```

---

### V2-REAL-005 — vercel/commerce

- **Pinned SHA:** `f7521d57d29f0eb3d23c1399cf9bb299d61fcd21`
- **Actual SHA:** `f7521d57d29f0eb3d23c1399cf9bb299d61fcd21`
- **SHA match:** PASS
- **Service path:** `.`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3000,
  "port_evidence_kind": [
    "framework_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** The repository uses Next.js with dev and start scripts and no port override in the inspected configuration; 3000 is the Next.js default.
- **Annotator notes:** Framework-default value must be checked against official documentation matching Next.js 15.6.0-canary.60 before promotion from draft. Repository evidence establishes framework and launch scripts, not the numeric default itself.

#### Existing evidence

**package.json — lines 3–9**
- Supports: `deployment_role`
```text
3:   "scripts": {
4:     "dev": "next dev --turbopack",
5:     "build": "next build",
6:     "start": "next start",
7:     "prettier": "prettier --write --ignore-unknown .",
8:     "prettier:check": "prettier --check --ignore-unknown .",
9:     "test": "pnpm prettier:check"
```

**package.json — lines 16–16**
- Supports: `service_type`
```text
16:     "next": "15.6.0-canary.60",
```

**next.config.ts — lines 1–17**
- Supports: `deployment_role`
```text
1: export default {
2:   experimental: {
3:     ppr: true,
4:     inlineCss: true,
5:     useCache: true,
6:   },
7:   images: {
8:     formats: ["image/avif", "image/webp"],
9:     remotePatterns: [
10:       {
11:         protocol: "https",
12:         hostname: "cdn.shopify.com",
13:         pathname: "/s/files/**",
14:       },
15:     ],
16:   },
17: };
```

**.env.example — lines 1–5**
- Supports: `port`
```text
1: COMPANY_NAME="Vercel Inc."
2: SITE_NAME="Next.js Commerce"
3: SHOPIFY_REVALIDATION_SECRET=""
4: SHOPIFY_STOREFRONT_ACCESS_TOKEN=""
5: SHOPIFY_STORE_DOMAIN="[your-shopify-store-subdomain].myshopify.com"
```

#### Automated source search

```text
package.json:4: "dev": "next dev --turbopack",
package.json:6: "start": "next start",
pnpm-lock.yaml:929: prettier-plugin-organize-imports: "*"
pnpm-lock.yaml:930: prettier-plugin-sort-imports: "*"
pnpm-lock.yaml:958: prettier-plugin-organize-imports:
pnpm-lock.yaml:960: prettier-plugin-sort-imports:
README.md:48: > Note: You should not commit your `.env` file or it will expose secrets that will allow others to control your Shopify store.
```

---

### V2-REAL-006 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `.`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "not_applicable",
  "service_type_value": null,
  "port": "not_applicable",
  "port_value": null,
  "port_evidence_kind": [
    "not_applicable"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `skip`
- **Rationale:** The root Dockerfile is parameterized by SERVICE_NAME and builds/runs a selected workspace service; the repository root is not one independently deployable application service.
- **Annotator notes:** Negative-control/filtering case. The Compose file also contains infrastructure services; do not count those as application services in the 12-service set.

#### Existing evidence

**Dockerfile — lines 28–43**
- Supports: `deployment_role`
```text
28: # Accept service to build as argument
29: ARG SERVICE_NAME
30: 
31: # Build target service
32: RUN npm run build --workspace=@food-delivery/${SERVICE_NAME}
33: 
34: FROM node:22-alpine AS production
35: 
36: WORKDIR /app
37: ARG SERVICE_NAME
38: ENV NODE_ENV=production
39: ENV SERVICE_NAME=${SERVICE_NAME}
40: 
41: COPY package*.json ./
42: COPY shared/package.json ./shared/
43: COPY services/${SERVICE_NAME}/package.json ./services/${SERVICE_NAME}/
```

**docker-compose.yml — lines 92–100**
- Supports: `deployment_role`
```text
92:   api-gateway:
93:     build:
94:       context: .
95:       args:
96:         SERVICE_NAME: api-gateway
97:     restart: unless-stopped
98:     ports:
99:       - '3000:3000'
100:     environment:
```

#### Automated source search

```text
docker-compose.dev.yml:24: exec weed server -dir=/data -s3 -s3.port=9000 -s3.config=/etc/seaweedfs/s3.json
docker-compose.dev.yml:28: ports:
docker-compose.dev.yml:67: ports:
docker-compose.dev.yml:76: ports:
docker-compose.dev.yml:88: ports:
docker-compose.e2e.yml:11: # Only the two ports a client needs are published, on non-default host ports:
docker-compose.e2e.yml:18: ports: !override
docker-compose.e2e.yml:22: ports: !reset []
docker-compose.e2e.yml:25: ports: !reset []
docker-compose.e2e.yml:28: ports: !reset []
docker-compose.e2e.yml:31: ports: !override
docker-compose.prod.yml:11: ports: []
docker-compose.prod.yml:14: ports: []
docker-compose.prod.yml:38: ports:
docker-compose.test.yml:24: exec weed server -dir=/data -s3 -s3.port=9000 -s3.config=/etc/seaweedfs/s3.json
docker-compose.test.yml:28: ports:
docker-compose.test.yml:67: ports:
docker-compose.test.yml:74: ports:
docker-compose.test.yml:78: ports:
docker-compose.test.yml:87: ports:
docker-compose.yml:2: # application services. Every app service exposes a GET /health endpoint used
docker-compose.yml:15: ports:
docker-compose.yml:35: ports:
docker-compose.yml:47: ZOOKEEPER_CLIENT_PORT: 2181
docker-compose.yml:61: ports:
docker-compose.yml:85: ports:
docker-compose.yml:98: ports:
gateway-main.txt:9: const PORT = process.env.PORT || 3000;
gateway-main.txt:41: await app.listen(PORT);
gateway-main.txt:42: console.log(\API Gateway running on port \\);
README.md:191: Every service, including the API Gateway, exposes a `/health` route used by Compose healthchecks. These are liveness checks; they do not prove that Kafka, Redis, or downstream services are reachable. Services generally follow `controllers →
README.md:246: Each HTTP service exposes Swagger UI at `http://localhost:<service-port>/docs`, and the API Gateway aggregates the service docs at `http://localhost:3000/docs`.
docker-compose.base.yml:35: ZOOKEEPER_CLIENT_PORT: 2181
docs/deployment.md:46: Internal containers communicate using Docker DNS names such as `http://order-service:3006`, `redis://redis:6379`, and `kafka:29092`. For local host access, Kafka is published as `127.0.0.1:9092` and is reachable from tools running on the ma
scripts/e2e.ts:747: throw new Error(`Driver card must expose only display fields, got ${JSON.stringify(card)}`);
scripts/e2e.ts:834: throw new Error(`Driver history must not expose the customer: ${JSON.stringify(done)}`);
.project-context/02-system-architecture.md:7: Client[Client apps] --> GW[API Gateway<br/>port 3000]
.project-context/03-service-map.md:5: | Service | Port | Depends on | Depended on by | Owns / persists | Publishes | Consumes |
.project-context/03-service-map.md:20: ## Port and route conventions
.project-context/06-api-gateway.md:57: The gateway sets up Swagger endpoints and exposes grouped API documentation, making the platform easier to explore without contacting each service individually. In addition to the live gateway docs, the repository now includes a generated p
.project-context/06-api-gateway.md:73: The Menu service remains a special case because its controllers are mounted at the root and therefore must be exposed under `/api/menus` at the gateway boundary without breaking the service’s own root-level internal paths.
.project-context/06-api-gateway.md:77: The gateway serves `GET /health` and `GET /health/live` from its own `HealthController`; both return `{ "status": "ok" }`, and `/health` is what the Compose healthcheck probes. They are liveness checks only: the gateway has no database, and
.project-context/07-auth-and-security.md:79: - Email verification (off by default: `EMAIL_VERIFICATION_REQUIRED=false`) and failed-login lockout (5 attempts → 15 minutes, generic "Invalid email or password") are implemented. While verification is required, register returns `{ userId, 
.project-context/08-docker-and-infra.md:17: - Port: `5432`
.project-context/08-docker-and-infra.md:29: - Port: `6379`
.project-context/08-docker-and-infra.md:44: - `zookeeper` runs on port `2181`
.project-context/08-docker-and-infra.md:45: - `kafka` runs on port `9092`
.project-context/08-docker-and-infra.md:46: - Kafka UI is exposed on `8085`
.project-context/08-docker-and-infra.md:55: - Dev and test overlays add a `media-storage` service on port `9000` (S3 API), with a persistent data volume. It runs SeaweedFS's S3 gateway rather than MinIO: MinIO's own images were pulled from Docker Hub (2026-09-11) and quay.io gated an
.project-context/08-docker-and-infra.md:81: Every app service, including the API Gateway, exposes a `/health` route and uses a Docker healthcheck like:
.project-context/08-docker-and-infra.md:83: - `wget --spider -q http://localhost:<port>/health`
.project-context/08-docker-and-infra.md:129: - container health checks assume the service exposes `/health` correctly
.project-context/11-testing-strategy.md:103: 4. confirm the gateway and dependencies still expose healthy endpoints
.project-context/12-environment-and-setup.md:68: 4. use the gateway on port `3000`
.project-context/12-environment-and-setup.md:82: ## Port map summary
.project-context/12-environment-and-setup.md:84: | Purpose | Port |
.project-context/14-glossary.md:4: The entry point for client requests. It forwards traffic to backend services and exposes a shared Swagger surface.
.project-context/16-current-state.md:38: | Email verification and failed-login lockout | Implemented (#203; real sending needs SES set up) | Registration emails a 6-digit code (HMAC-stored, 10 min, single use, 5 attempts; resend 1/min and 5/h per address, 20/h per IP) through the 
.project-context/16-current-state.md:78: | (#203) | Verification emails: `EmailSender` port (`DisabledEmailSender`, Redis `TestEmailSender`, `SesEmailSender` on SESv2 with one retry on throttling/5xx); 6-digit codes (HMAC, 10 min, single use via compare-and-set, 5 attempts then in
docs/books/13-e2e-ui-automation.md:176: - Control server in `delivery-plus-customer-app/e2e/scripts/run.mjs` (port `8090`) exposes actions: `restaurant/prepare`, `restaurant/ready`, `restaurant/dispatch`, `driver/pickup`, `driver/start`, `driver/complete`, `gateway/stop`, `gatewa
docs/books/13-e2e-ui-automation.md:186: ### 9. Security — the control server can stop containers; it must never be exposed outside the CI runner/localhost.
docs/books/14-docker-and-containers.md:189: - **Port publishing** (`ports: '127.0.0.1:9092:9092'`) maps a host port to a container port; without it the port is reachable only inside the network.
docs/books/14-docker-and-containers.md:190: - Binding to `127.0.0.1` on the host keeps a published port off the LAN.
docs/books/14-docker-and-containers.md:206: - The E2E project has its own network and publishes only `127.0.0.1:3100` (gateway) and `127.0.0.1:9100` (S3) — `ports: !reset []` removes the others.
docs/books/14-docker-and-containers.md:305: - Service health checks: `wget --spider -q http://localhost:<port>/health/ready` (the api-gateway, which has no readiness route, uses `/health`), every 5 s, 10 retries; services `depends_on` PostgreSQL/Redis/Kafka (and other services) with 
docs/books/14-docker-and-containers.md:307: - E2E overlay uses `ports: !override` / `!reset` to change published ports without copying the files.
docs/books/14-docker-and-containers.md:318: ### 9. Security — health endpoints are public through the gateway's own `/health`; service health endpoints aren't exposed by the gateway routes.
docs/books/15-linux-and-os.md:253: - **Port**: a number identifying a socket on a host; a server **listens** on `IP:port`.
docs/books/15-linux-and-os.md:264: - Inside containers, services listen on `0.0.0.0:<port>`; they reach each other by DNS names, never `localhost`.
docs/books/15-linux-and-os.md:279: ### 9. Security — binding to `0.0.0.0` on a host exposes a port to every network the host is on; the dev overlay binds Kafka, Kafka UI and S3 to `127.0.0.1`.
docs/books/16-networking.md:79: A published port is a NAT rule on the host. An unpublished port has no rule — unreachable from outside.
docs/books/16-networking.md:94: ### 12. Verification — two different subnets; no port conflicts because the E2E stack publishes `3100`/`9100` instead of `3000`/`9000`.
docs/books/16-networking.md:98: - *Intermediate:* How does Docker publish a port?
docs/books/16-networking.md:289: - Physical device: the laptop's LAN IP, and the gateway port must be reachable on the LAN (dev overlay publishes `3000` on all interfaces).
docs/books/17-security-engineering.md:236: ### 10. Operations — expose rate-limit headers (`Retry-After`) so well-behaved clients back off (not implemented).
docs/books/19-kubernetes.md:84: httpGet: { path: /health/ready, port: 3006 }
docs/books/19-kubernetes.md:88: httpGet: { path: /health/live, port: 3006 }
docs/books/19-kubernetes.md:135: | `ports: []` for infrastructure | no Ingress/LoadBalancer for them; NetworkPolicy |
docs/books/20-observability.md:136: ### 9. Security — metrics endpoints can leak internals; don't expose them through the gateway.
docs/books/20-observability.md:211: - **CURRENT:** every service except the gateway exposes `/health`, `/health/live`, `/health/ready`; the gateway exposes `/health` and `/health/live`. Compose probes `/health/ready`, and `/health` for the gateway.
docs/books/23-geo-location-systems.md:82: ### 9. Security — don't expose "all drivers near me" with exact positions to customers.
docs/books/25-payment-systems.md:181: - **Provider abstraction** (port): `authorize`, `capture`, `void`, `refund`, `getStatus` — with sandbox and production adapters.
docs/books/28-architecture-evolution.md:116: | Simulated payments → real gateway via adapter | strangler behind the provider port — **FUTURE** |
docs/books/code-reading-guide.md:15: | `main.ts` | bootstrap: global pipes, filters, Swagger, port | you need startup behaviour |
docs/books/01-software-engineering-fundamentals.md:89: - **Abstraction**: expose *what* something does, hide *how*.
docs/books/01-software-engineering-fundamentals.md:498: Should the gateway expose service-shaped routes (`/api/orders`, `/api/deliveries`) or client-shaped routes (`/api/customer/orders/:id/overview`)? What does each mean for team ownership?
docs/books/03-http-apis-and-web.md:153: Should the gateway validate JWTs (defence in depth, one place) or should only services (as today, issue #37)? What does each mean when a service is accidentally exposed directly?
docs/books/04-database-fundamentals.md:654: - **CURRENT (good):** the production overlay requires credentials (`${POSTGRES_PASSWORD:?…}`) and publishes no database port; passwords are bcrypt hashes (`services/auth-service/src/services/auth.service.ts`, 10 rounds); verification tokens
docs/books/06-redis.md:36: - **Single-threaded command execution**: each command runs to completion before the next starts → every single command is atomic. (I/O threads exist; execution is still serial.)
docs/books/06-redis.md:43: `RedisModule.register({ url })` in `shared/src/redis/redis.module.ts` creates one `ioredis` client per service process and exposes it as `REDIS_CLIENT`, plus `CacheService`, `RateLimiterService` and `RateLimitGuard`.
docs/books/07-kafka.md:592: ### 7. Trade-offs — Kafka UI is convenient but is itself an unauthenticated admin console; never expose it publicly.
docs/books/07-kafka.md:594: ### 9. Security — Kafka UI and the broker port (`127.0.0.1:9092` in dev) must not be internet-reachable.
docs/books/09-distributed-systems.md:61: - *Intermediate:* Name three fallacies of distributed computing and where Delivery Plus is exposed to them.
docs/books/11-nestjs-typescript-backend.md:53: return { module: KafkaModule, providers, exports: [KafkaProducerService, KafkaConsumerService] };
docs/books/11-nestjs-typescript-backend.md:152: - **Fail-fast configuration**: read env vars once at startup, validate, expose a typed config object.
docs/books/12-testing-engineering.md:160: (The dev overlay does not publish PostgreSQL's port; run this against the test overlay — `docker compose -f docker-compose.base.yml -f docker-compose.test.yml up -d postgres` publishes `5432` — or from inside the network.)
docs/openapi/delivery-plus-public.json:6: "description": "Public Gateway contract for the Delivery Plus food delivery platform. This specification exposes the canonical public paths behind the API Gateway and intentionally excludes internal-only service routes."
docs/roadmap/production.md:140: | #203 | backend | feat(auth): actually deliver verification emails through an EmailSender port | — | ✅ closed |
docs/roadmap/production.md:228: | #223 | backend | feat(payment-service): PaymentProvider port; the simulator can no longer run in production | — | open |
docs/runbooks/local-stack-troubleshooting.md:24: Infrastructure services are PostgreSQL, Redis, Zookeeper, Kafka, Kafka UI, and (in the dev and test overlays) `media-storage` (SeaweedFS S3 gateway on port `9000`) with its one-shot `media-storage-init` bucket initializer. Application servi
docs/runbooks/local-stack-troubleshooting.md:28: Compose probes `/health` on every service, including the API Gateway on port `3000`. The gateway's route is liveness only: a healthy gateway proves its process responds, not that downstream routes work. Test a known proxied route separately
docs/runbooks/local-stack-troubleshooting.md:30: The domain services expose `/health` routes. Their readiness controllers may query PostgreSQL, but application readiness does not generally verify Kafka or Redis availability.
docs/services/api-gateway.md:4: The API Gateway is the single public entry point for the platform. It proxies traffic to the downstream microservices and exposes the combined Swagger UI at `/docs`.
docs/services/api-gateway.md:21: The service listens on port `3000` by default and is configured via environment variables such as `AUTH_SERVICE_URL`, `USER_SERVICE_URL`, `ORDER_SERVICE_URL`, etc.
docs/services/api-gateway.md:54: - `PORT` (default: `3000`)
docs/services/api-gateway.md:71: `GET /health` and `GET /health/live` return `{ "status": "ok" }` and back the Compose healthcheck on port `3000`. They are liveness checks only: they do not verify that downstream services are reachable.
docs/services/auth-service.md:165: - `PORT` (default: `3001`)
docs/services/cart-service.md:67: - `PORT` (default: `3005`)
docs/services/delivery-service.md:63: - `PORT` (default: `3008`)
docs/services/driver-service.md:35: - `PORT` (default: `3009`)
docs/services/menu-service.md:59: - `PORT` (default: `3004`)
docs/services/notification-service.md:64: - `PORT` (default: `3011`)
docs/services/order-service.md:112: - `PORT` (default: `3006`)
docs/services/payment-service.md:7: From `services/payment-service/src/controllers/payments.controller.ts` (exposed through the gateway under `/api/payments`):
docs/services/payment-service.md:167: - `PORT` (default: `3007`)
docs/services/restaurant-service.md:33: - `PORT` (default: `3003`)
docs/services/tracking-service.md:4: Collects real-time driver location updates and exposes delivery-tracking summaries.
docs/services/tracking-service.md:131: - **Driver reports:** `POST /tracking/location` stores the position as before, then publishes `tracking:driver:{userId}` on Redis.
docs/services/tracking-service.md:177: - `PORT` (default: `3010`)
docs/services/user-service.md:47: SMS goes through the `SmsSender` port (`src/sms/sms-sender.ts`). No real provider is implemented yet, and `SMS_PROVIDER` decides what runs:
[MATCH LIMIT REACHED]
```

---

### V2-REAL-006-01 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/api-gateway/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3000,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** api-gateway has a concrete application listener and an environment-overridable default port of 3000.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/api-gateway/src/main.ts — lines 97–99**
- Supports: `port`
```text
97:   const app = await NestFactory.create(AppModule);
98: 
99:   const PORT = process.env.PORT || 3000;
```

**services/api-gateway/src/main.ts — lines 145–147**
- Supports: `port`
```text
145:   });
146: 
147:   await app.listen(PORT);
```

**docker-compose.yml — lines 92–100**
- Supports: `deployment_role`
```text
92:   api-gateway:
93:     build:
94:       context: .
95:       args:
96:         SERVICE_NAME: api-gateway
97:     restart: unless-stopped
98:     ports:
99:       - '3000:3000'
100:     environment:
```

#### Automated source search

```text
services/api-gateway/src/app.module.ts:5: imports: [],
services/api-gateway/src/edge.spec.ts:37: await new Promise<void>((resolve) => upstream.listen(0, '127.0.0.1', resolve));
services/api-gateway/src/edge.spec.ts:38: const target = `http://127.0.0.1:${(upstream.address() as AddressInfo).port}`;
services/api-gateway/src/edge.spec.ts:46: await new Promise<void>((resolve) => gateway.listen(0, '127.0.0.1', resolve));
services/api-gateway/src/edge.spec.ts:47: gatewayUrl = `http://127.0.0.1:${(gateway.address() as AddressInfo).port}`;
services/api-gateway/src/edge.spec.ts:125: await new Promise<void>((resolve) => upstream.listen(0, '127.0.0.1', resolve));
services/api-gateway/src/edge.spec.ts:126: const target = `http://127.0.0.1:${(upstream.address() as AddressInfo).port}`;
services/api-gateway/src/edge.spec.ts:134: await new Promise<void>((resolve) => gateway.listen(0, '127.0.0.1', resolve));
services/api-gateway/src/edge.spec.ts:135: gatewayUrl = `http://127.0.0.1:${(gateway.address() as AddressInfo).port}`;
services/api-gateway/src/main.spec.ts:107: it('exposes owner restaurant selection and hides the internal ownership oracle', () => {
services/api-gateway/src/main.ts:99: const PORT = process.env.PORT || 3000;
services/api-gateway/src/main.ts:147: await app.listen(PORT);
services/api-gateway/src/main.ts:149: console.log(`API Gateway running on port ${PORT}`);
services/api-gateway/src/main.ts:150: console.log(`Swagger UI available at http://localhost:${PORT}/docs`);
services/api-gateway/src/public-openapi.ts:559: 'Public Gateway contract for the Delivery Plus food delivery platform. This specification exposes the canonical public paths behind the API Gateway and intentionally excludes internal-only service routes.',
services/api-gateway/src/controllers/health.controller.ts:10: // same liveness-style checks the other services expose, not a /ready
```

---

### V2-REAL-006-02 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/auth-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3001,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** auth-service has a concrete application listener and an environment-overridable default port of 3001.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/auth-service/src/config/app-config.ts — lines 53–53**
- Supports: `port`
```text
53:     port: parseInt(process.env.PORT || '3001', 10),
```

**services/auth-service/src/main.ts — lines 33–33**
- Supports: `port`
```text
33:   await app.listen(config.port);
```

**docker-compose.yml — lines 142–160**
- Supports: `deployment_role`
```text
142:   auth-service:
143:     build:
144:       context: .
145:       args:
146:         SERVICE_NAME: auth-service
147:     restart: unless-stopped
148:     environment:
149:       - NODE_ENV=production
150:       - DATABASE_URL=postgres://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-postgres}@postgres:5432/auth_service
151:       - REDIS_URL=redis://redis:6379
152:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
153:       - INTERNAL_AUTH_SECRET=${INTERNAL_AUTH_SECRET:-local-internal-auth-development-only}
154:       - USER_SERVICE_URL=http://user-service:3002
155:     healthcheck:
156:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3001/health/ready']
157:       interval: 5s
158:       timeout: 5s
159:       retries: 10
160:     depends_on:
```

#### Automated source search

```text
services/auth-service/src/app.module.ts:16: imports: [
services/auth-service/src/main.ts:33: await app.listen(config.port);
services/auth-service/src/main.ts:34: logger.info(`${config.serviceName} listening on port ${config.port}`, {
services/auth-service/src/config/app-config.ts:7: port: number;
services/auth-service/src/config/app-config.ts:53: port: parseInt(process.env.PORT || '3001', 10),
services/auth-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/auth-service/src/controllers/auth.controller.http.spec.ts:73: imports: [JwtModule.register({ secret: JWT_SECRET, signOptions: { expiresIn: '15m' } })],
services/auth-service/src/controllers/auth.controller.http.spec.ts:121: await app.listen(0, '127.0.0.1');
services/auth-service/src/database/typeorm.config.spec.ts:55: it('exposes exactly one default DataSource export for the migration CLI', () => {
services/auth-service/src/email/email-sender.ts:18: * Port for sending email (#203), mirroring user-service's SmsSender (#153). Production runs with
services/auth-service/src/services/auth.service.spec.ts:71: port: 3001,
services/auth-service/src/modules/auth/auth.module.ts:24: imports: [
```

---

### V2-REAL-006-03 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/user-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3002,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** user-service has a concrete application listener and an environment-overridable default port of 3002.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/user-service/src/config/app-config.ts — lines 33–33**
- Supports: `port`
```text
33:     port: parseInt(process.env.PORT || '3002', 10),
```

**services/user-service/src/main.ts — lines 33–33**
- Supports: `port`
```text
33:   await app.listen(config.port);
```

**docker-compose.yml — lines 164–182**
- Supports: `deployment_role`
```text
164:   user-service:
165:     build:
166:       context: .
167:       args:
168:         SERVICE_NAME: user-service
169:     restart: unless-stopped
170:     environment:
171:       - NODE_ENV=production
172:       - DATABASE_URL=postgres://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-postgres}@postgres:5432/user_service
173:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
174:       - SYSTEM_JWT_SECRET=${SYSTEM_JWT_SECRET:?SYSTEM_JWT_SECRET must be set, this stack runs with NODE_ENV=production}
175:       - REDIS_URL=redis://redis:6379
176:       - INTERNAL_AUTH_SECRET=${INTERNAL_AUTH_SECRET:-local-internal-auth-development-only}
177:       - ORDER_SERVICE_URL=http://order-service:3006
178:     healthcheck:
179:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3002/health/ready']
180:       interval: 5s
181:       timeout: 5s
182:       retries: 10
```

#### Automated source search

```text
services/user-service/src/app.module.ts:16: imports: [
services/user-service/src/main.ts:33: await app.listen(config.port);
services/user-service/src/main.ts:34: logger.info(`${config.serviceName} listening on port ${config.port}`, {
services/user-service/src/config/app-config.ts:6: port: number;
services/user-service/src/config/app-config.ts:33: port: parseInt(process.env.PORT || '3002', 10),
services/user-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/user-service/src/database/typeorm.config.spec.ts:54: it('exposes exactly one default DataSource export for the migration CLI', () => {
services/user-service/src/sms/sms-sender.ts:5: * Port for sending text messages (#153). No real provider is wired in yet: production runs with
services/user-service/src/modules/users/users.module.ts:19: imports: [
```

---

### V2-REAL-006-04 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/restaurant-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3003,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** restaurant-service has a concrete application listener and an environment-overridable default port of 3003.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/restaurant-service/src/config/app-config.ts — lines 22–22**
- Supports: `port`
```text
22:     port: parseInt(process.env.PORT || '3003', 10),
```

**services/restaurant-service/src/main.ts — lines 26–26**
- Supports: `port`
```text
26:   await app.listen(config.port);
```

**docker-compose.yml — lines 189–207**
- Supports: `deployment_role`
```text
189:   restaurant-service:
190:     build:
191:       context: .
192:       args:
193:         SERVICE_NAME: restaurant-service
194:     restart: unless-stopped
195:     environment:
196:       - NODE_ENV=production
197:       - DATABASE_URL=postgres://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-postgres}@postgres:5432/restaurant_service
198:       - REDIS_URL=redis://redis:6379
199:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
200:       - INTERNAL_AUTH_SECRET=${INTERNAL_AUTH_SECRET:-local-internal-auth-development-only}
201:       - INTERNAL_AUTH_ALLOWED_SERVICES=${INTERNAL_AUTH_ALLOWED_SERVICES:-menu-service,order-service}
202:     healthcheck:
203:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3003/health/ready']
204:       interval: 5s
205:       timeout: 5s
206:       retries: 10
207:     depends_on:
```

#### Automated source search

```text
services/restaurant-service/src/app.module.ts:14: imports: [
services/restaurant-service/src/main.ts:26: await app.listen(config.port);
services/restaurant-service/src/main.ts:27: logger.info(`${config.serviceName} listening on port ${config.port}`, { event: 'service.started' });
services/restaurant-service/src/config/app-config.ts:5: port: number;
services/restaurant-service/src/config/app-config.ts:22: port: parseInt(process.env.PORT || '3003', 10),
services/restaurant-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/restaurant-service/src/controllers/restaurants.controller.spec.ts:38: imports: [JwtModule.register({ secret: jwtSecret })],
services/restaurant-service/src/controllers/restaurants.controller.spec.ts:60: await app.listen(0, '127.0.0.1');
services/restaurant-service/src/database/typeorm.config.spec.ts:53: it('exposes exactly one default DataSource export for the migration CLI', () => {
services/restaurant-service/src/modules/restaurants/restaurants.module.ts:13: imports: [
```

---

### V2-REAL-006-05 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/menu-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3004,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** menu-service has a concrete application listener and an environment-overridable default port of 3004.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/menu-service/src/config/app-config.ts — lines 23–23**
- Supports: `port`
```text
23:     port: parseInt(process.env.PORT || '3004', 10),
```

**services/menu-service/src/main.ts — lines 26–26**
- Supports: `port`
```text
26:   await app.listen(config.port);
```

**docker-compose.yml — lines 211–232**
- Supports: `deployment_role`
```text
211:   menu-service:
212:     build:
213:       context: .
214:       args:
215:         SERVICE_NAME: menu-service
216:     restart: unless-stopped
217:     environment:
218:       - NODE_ENV=production
219:       - DATABASE_URL=postgres://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-postgres}@postgres:5432/menu_service
220:       - REDIS_URL=redis://redis:6379
221:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
222:       - RESTAURANT_SERVICE_URL=http://restaurant-service:3003
223:       - INTERNAL_AUTH_SECRET=${INTERNAL_AUTH_SECRET:-local-internal-auth-development-only}
224:       - INTERNAL_AUTH_SERVICE=menu-service
225:     healthcheck:
226:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3004/health/ready']
227:       interval: 5s
228:       timeout: 5s
229:       retries: 10
230:     depends_on:
231:       postgres:
232:         condition: service_healthy
```

#### Automated source search

```text
services/menu-service/src/app.module.ts:16: imports: [
services/menu-service/src/main.ts:26: await app.listen(config.port);
services/menu-service/src/main.ts:27: logger.info(`${config.serviceName} listening on port ${config.port}`, { event: 'service.started' });
services/menu-service/src/config/app-config.ts:5: port: number;
services/menu-service/src/config/app-config.ts:23: port: parseInt(process.env.PORT || '3004', 10),
services/menu-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/menu-service/src/controllers/menu.controller.spec.ts:20: imports: [JwtModule.register({ secret: jwtSecret })],
services/menu-service/src/controllers/menu.controller.spec.ts:37: await app.listen(0, '127.0.0.1');
services/menu-service/src/database/typeorm.config.spec.ts:54: it('exposes exactly one default DataSource export for the migration CLI', () => {
services/menu-service/src/modules/menu/menu.module.ts:17: imports: [
```

---

### V2-REAL-006-06 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/cart-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3005,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** cart-service has a concrete application listener and an environment-overridable default port of 3005.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/cart-service/src/config/app-config.ts — lines 22–22**
- Supports: `port`
```text
22:     port: parseInt(process.env.PORT || '3005', 10),
```

**services/cart-service/src/main.ts — lines 26–26**
- Supports: `port`
```text
26:   await app.listen(config.port);
```

**docker-compose.yml — lines 236–254**
- Supports: `deployment_role`
```text
236:   cart-service:
237:     build:
238:       context: .
239:       args:
240:         SERVICE_NAME: cart-service
241:     restart: unless-stopped
242:     environment:
243:       - NODE_ENV=production
244:       - REDIS_URL=redis://redis:6379
245:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
246:       - MENU_SERVICE_URL=http://menu-service:3004
247:     healthcheck:
248:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3005/health/ready']
249:       interval: 5s
250:       timeout: 5s
251:       retries: 10
252:     depends_on:
253:       redis:
254:         condition: service_healthy
```

#### Automated source search

```text
services/cart-service/src/app.module.ts:8: imports: [ConfigModule, RedisModule.register({ url: process.env.REDIS_URL || 'redis://localhost:6379' }), CartModule],
services/cart-service/src/main.ts:26: await app.listen(config.port);
services/cart-service/src/main.ts:27: logger.info(`${config.serviceName} listening on port ${config.port}`, { event: 'service.started' });
services/cart-service/src/config/app-config.ts:5: port: number;
services/cart-service/src/config/app-config.ts:22: port: parseInt(process.env.PORT || '3005', 10),
services/cart-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/cart-service/src/modules/cart/cart.module.ts:10: imports: [
services/cart-service/src/modules/cart/cart.module.ts:18: exports: [CartRepository],
```

---

### V2-REAL-006-07 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/order-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3006,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** order-service has a concrete application listener and an environment-overridable default port of 3006.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/order-service/src/config/app-config.ts — lines 34–34**
- Supports: `port`
```text
34:     port: parseInt(process.env.PORT || '3006', 10),
```

**services/order-service/src/main.ts — lines 26–26**
- Supports: `port`
```text
26:   await app.listen(config.port);
```

**docker-compose.yml — lines 258–287**
- Supports: `deployment_role`
```text
258:   order-service:
259:     build:
260:       context: .
261:       args:
262:         SERVICE_NAME: order-service
263:     restart: unless-stopped
264:     environment:
265:       - NODE_ENV=production
266:       - DATABASE_URL=postgres://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-postgres}@postgres:5432/order_service
267:       - REDIS_URL=redis://redis:6379
268:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
269:       - SYSTEM_JWT_SECRET=${SYSTEM_JWT_SECRET:?SYSTEM_JWT_SECRET must be set, this stack runs with NODE_ENV=production}
270:       - KAFKA_BROKER=kafka:29092
271:       - CART_SERVICE_URL=http://cart-service:3005
272:       - RESTAURANT_SERVICE_URL=http://restaurant-service:3003
273:       - USER_SERVICE_URL=http://user-service:3002
274:       - INTERNAL_AUTH_SECRET=${INTERNAL_AUTH_SECRET:-local-internal-auth-development-only}
275:       - INTERNAL_AUTH_SERVICE=order-service
276:     healthcheck:
277:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3006/health/ready']
278:       interval: 5s
279:       timeout: 5s
280:       retries: 10
281:     depends_on:
282:       postgres:
283:         condition: service_healthy
284:       kafka:
285:         condition: service_healthy
286:       cart-service:
287:         condition: service_healthy
```

#### Automated source search

```text
services/order-service/src/app.module.ts:15: imports: [
services/order-service/src/main.ts:26: await app.listen(config.port);
services/order-service/src/main.ts:27: logger.info(`${config.serviceName} listening on port ${config.port}`, { event: 'service.started' });
services/order-service/src/config/app-config.ts:8: port: number;
services/order-service/src/config/app-config.ts:34: port: parseInt(process.env.PORT || '3006', 10),
services/order-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/order-service/src/controllers/orders.controller.spec.ts:30: imports: [JwtModule.register({ secret: jwtSecret })],
services/order-service/src/controllers/orders.controller.spec.ts:55: await app.listen(0, '127.0.0.1');
services/order-service/src/database/typeorm.config.spec.ts:54: it('exposes exactly one default DataSource export for the migration CLI', () => {
services/order-service/src/modules/orders/orders.module.ts:17: imports: [
```

---

### V2-REAL-006-08 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/payment-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3007,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** payment-service has a concrete application listener and an environment-overridable default port of 3007.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/payment-service/src/config/app-config.ts — lines 80–80**
- Supports: `port`
```text
80:     port: parseInt(process.env.PORT || '3007', 10),
```

**services/payment-service/src/main.ts — lines 34–34**
- Supports: `port`
```text
34:   await app.listen(config.port);
```

**docker-compose.yml — lines 291–317**
- Supports: `deployment_role`
```text
291:   payment-service:
292:     build:
293:       context: .
294:       args:
295:         SERVICE_NAME: payment-service
296:     restart: unless-stopped
297:     environment:
298:       - NODE_ENV=production
299:       - DATABASE_URL=postgres://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-postgres}@postgres:5432/payment_service
300:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
301:       - SYSTEM_JWT_SECRET=${SYSTEM_JWT_SECRET:?SYSTEM_JWT_SECRET must be set, this stack runs with NODE_ENV=production}
302:       - KAFKA_BROKER=kafka:29092
303:       - ORDER_SERVICE_URL=http://order-service:3006
304:       # #201: payment-service refuses to start in production with only the payment simulator.
305:       # This all-in-one local stack is a closed demo, so it opts in explicitly (startup logs a warning).
306:       # docker-compose.prod.yml does not: a real deployment stays blocked until a real provider exists.
307:       - PAYMENT_SIMULATOR_IN_PRODUCTION=true
308:     healthcheck:
309:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3007/health/ready']
310:       interval: 5s
311:       timeout: 5s
312:       retries: 10
313:     depends_on:
314:       postgres:
315:         condition: service_healthy
316:       kafka:
317:         condition: service_healthy
```

#### Automated source search

```text
services/payment-service/src/app.module.ts:15: imports: [
services/payment-service/src/main.ts:34: await app.listen(config.port);
services/payment-service/src/main.ts:35: logger.info(`${config.serviceName} listening on port ${config.port}`, { event: 'service.started' });
services/payment-service/src/config/app-config.ts:6: port: number;
services/payment-service/src/config/app-config.ts:80: port: parseInt(process.env.PORT || '3007', 10),
services/payment-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/payment-service/src/controllers/payments.controller.spec.ts:34: imports: [JwtModule.register({ secret: jwtSecret })],
services/payment-service/src/controllers/payments.controller.spec.ts:61: await app.listen(0, '127.0.0.1');
services/payment-service/src/database/typeorm.config.spec.ts:53: it('exposes exactly one default DataSource export for the migration CLI', () => {
services/payment-service/src/modules/payments/payments.module.ts:15: imports: [
```

---

### V2-REAL-006-09 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/delivery-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3008,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** delivery-service has a concrete application listener and an environment-overridable default port of 3008.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/delivery-service/src/config/app-config.ts — lines 38–38**
- Supports: `port`
```text
38:     port: parseInt(process.env.PORT || '3008', 10),
```

**services/delivery-service/src/main.ts — lines 26–26**
- Supports: `port`
```text
26:   await app.listen(config.port);
```

**docker-compose.yml — lines 321–351**
- Supports: `deployment_role`
```text
321:   delivery-service:
322:     build:
323:       context: .
324:       args:
325:         SERVICE_NAME: delivery-service
326:     restart: unless-stopped
327:     environment:
328:       - NODE_ENV=production
329:       - DATABASE_URL=postgres://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-postgres}@postgres:5432/delivery_service
330:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
331:       - SYSTEM_JWT_SECRET=${SYSTEM_JWT_SECRET:?SYSTEM_JWT_SECRET must be set, this stack runs with NODE_ENV=production}
332:       - REDIS_URL=redis://redis:6379
333:       - KAFKA_BROKER=kafka:29092
334:       - ORDER_SERVICE_URL=http://order-service:3006
335:       - DRIVER_SERVICE_URL=http://driver-service:3009
336:       - RESTAURANT_SERVICE_URL=http://restaurant-service:3003
337:       - USER_SERVICE_URL=http://user-service:3002
338:     healthcheck:
339:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3008/health/ready']
340:       interval: 5s
341:       timeout: 5s
342:       retries: 10
343:     depends_on:
344:       postgres:
345:         condition: service_healthy
346:       redis:
347:         condition: service_healthy
348:       kafka:
349:         condition: service_healthy
350:       order-service:
351:         condition: service_healthy
```

#### Automated source search

```text
services/delivery-service/src/app.module.ts:17: imports: [
services/delivery-service/src/main.ts:26: await app.listen(config.port);
services/delivery-service/src/main.ts:27: logger.info(`${config.serviceName} listening on port ${config.port}`, { event: 'service.started' });
services/delivery-service/src/config/app-config.ts:6: port: number;
services/delivery-service/src/config/app-config.ts:38: port: parseInt(process.env.PORT || '3008', 10),
services/delivery-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/delivery-service/src/database/typeorm.config.spec.ts:53: it('exposes exactly one default DataSource export for the migration CLI', () => {
services/delivery-service/src/services/driver-history.service.spec.ts:123: it('never exposes customer identity, notes or coordinates', async () => {
services/delivery-service/src/modules/deliveries/deliveries.module.ts:28: imports: [
```

---

### V2-REAL-006-10 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/driver-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3009,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** driver-service has a concrete application listener and an environment-overridable default port of 3009.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/driver-service/src/config/app-config.ts — lines 30–30**
- Supports: `port`
```text
30:     port: parseInt(process.env.PORT || '3009', 10),
```

**services/driver-service/src/main.ts — lines 26–26**
- Supports: `port`
```text
26:   await app.listen(config.port);
```

**docker-compose.yml — lines 355–375**
- Supports: `deployment_role`
```text
355:   driver-service:
356:     build:
357:       context: .
358:       args:
359:         SERVICE_NAME: driver-service
360:     restart: unless-stopped
361:     environment:
362:       - NODE_ENV=production
363:       - DATABASE_URL=postgres://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-postgres}@postgres:5432/driver_service
364:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
365:       - SYSTEM_JWT_SECRET=${SYSTEM_JWT_SECRET:?SYSTEM_JWT_SECRET must be set, this stack runs with NODE_ENV=production}
366:       - USER_SERVICE_URL=http://user-service:3002
367:       - KAFKA_BROKER=kafka:29092
368:     healthcheck:
369:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3009/health/ready']
370:       interval: 5s
371:       timeout: 5s
372:       retries: 10
373:     depends_on:
374:       postgres:
375:         condition: service_healthy
```

#### Automated source search

```text
services/driver-service/src/app.module.ts:14: imports: [
services/driver-service/src/main.ts:26: await app.listen(config.port);
services/driver-service/src/main.ts:27: logger.info(`${config.serviceName} listening on port ${config.port}`, { event: 'service.started' });
services/driver-service/src/config/app-config.ts:7: port: number;
services/driver-service/src/config/app-config.ts:30: port: parseInt(process.env.PORT || '3009', 10),
services/driver-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/driver-service/src/controllers/drivers.controller.spec.ts:44: imports: [JwtModule.register({ secret: jwtSecret })],
services/driver-service/src/controllers/drivers.controller.spec.ts:81: await app.listen(0, '127.0.0.1');
services/driver-service/src/database/typeorm.config.spec.ts:53: it('exposes exactly one default DataSource export for the migration CLI', () => {
services/driver-service/src/modules/drivers/drivers.module.ts:12: imports: [
```

---

### V2-REAL-006-11 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/tracking-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3010,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** tracking-service has a concrete application listener and an environment-overridable default port of 3010.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/tracking-service/src/config/app-config.ts — lines 32–32**
- Supports: `port`
```text
32:     port: parseInt(process.env.PORT || '3010', 10),
```

**services/tracking-service/src/main.ts — lines 26–26**
- Supports: `port`
```text
26:   await app.listen(config.port);
```

**docker-compose.yml — lines 379–404**
- Supports: `deployment_role`
```text
379:   tracking-service:
380:     build:
381:       context: .
382:       args:
383:         SERVICE_NAME: tracking-service
384:     restart: unless-stopped
385:     environment:
386:       - NODE_ENV=production
387:       - REDIS_URL=redis://redis:6379
388:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
389:       - SYSTEM_JWT_SECRET=${SYSTEM_JWT_SECRET:?SYSTEM_JWT_SECRET must be set, this stack runs with NODE_ENV=production}
390:       - DELIVERY_SERVICE_URL=http://delivery-service:3008
391:       - DRIVER_SERVICE_URL=http://driver-service:3009
392:       - KAFKA_BROKER=kafka:29092
393:     healthcheck:
394:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3010/health/ready']
395:       interval: 5s
396:       timeout: 5s
397:       retries: 10
398:     depends_on:
399:       kafka:
400:         condition: service_healthy
401:       redis:
402:         condition: service_healthy
403:       delivery-service:
404:         condition: service_healthy
```

#### Automated source search

```text
services/tracking-service/src/app.module.ts:8: imports: [
services/tracking-service/src/main.ts:26: await app.listen(config.port);
services/tracking-service/src/main.ts:27: logger.info(`${config.serviceName} listening on port ${config.port}`, { event: 'service.started' });
services/tracking-service/src/config/app-config.ts:6: port: number;
services/tracking-service/src/config/app-config.ts:32: port: parseInt(process.env.PORT || '3010', 10),
services/tracking-service/src/config/config.module.ts:7: exports: [APP_CONFIG],
services/tracking-service/src/controllers/tracking.controller.spec.ts:12: it('no longer exposes driver locations publicly: JWT + role guard on GET /tracking/driver/:userId', () => {
services/tracking-service/src/services/tracking.service.spec.ts:64: it('a driver with no active delivery (none yet, delivered or cancelled) cannot report: 409, nothing stored or pushed', async () => {
services/tracking-service/src/modules/tracking/tracking.module.ts:16: imports: [
services/tracking-service/src/modules/tracking/tracking.module.ts:35: exports: [LocationRepository],
```

---

### V2-REAL-006-12 — Delivery-Plus0/delivery-plus

- **Pinned SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **Actual SHA:** `0d2fa8a27090beecd39d16472a1412dcf64df775`
- **SHA match:** PASS
- **Service path:** `services/notification-service/`
- **Review status:** `draft_pending_human_review`

#### Draft decision

```json
{
  "service_type": "known",
  "service_type_value": "http",
  "port": "known",
  "port_value": 3011,
  "port_evidence_kind": [
    "listener_binding",
    "environment_default"
  ]
}
```

- **should_call_llm:** `False`
- **expected_action:** `accept_deterministic`
- **Rationale:** notification-service has a concrete application listener and an environment-overridable default port of 3011.
- **Annotator notes:** The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port.

#### Existing evidence

**services/notification-service/src/config/app-config.ts — lines 20–20**
- Supports: `port`
```text
20:     port: parseInt(process.env.PORT || '3011', 10),
```

**services/notification-service/src/main.ts — lines 26–26**
- Supports: `port`
```text
26:   await app.listen(config.port);
```

**docker-compose.yml — lines 408–430**
- Supports: `deployment_role`
```text
408:   notification-service:
409:     build:
410:       context: .
411:       args:
412:         SERVICE_NAME: notification-service
413:     restart: unless-stopped
414:     environment:
415:       - NODE_ENV=production
416:       - DATABASE_URL=postgres://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-postgres}@postgres:5432/notification_service
417:       - JWT_SECRET=${JWT_SECRET:-local-development-only}
418:       - REDIS_URL=redis://redis:6379
419:       - KAFKA_BROKER=kafka:29092
420:     healthcheck:
421:       test: ['CMD', 'wget', '--spider', '-q', 'http://localhost:3011/health/ready']
422:       interval: 5s
423:       timeout: 5s
424:       retries: 10
425:     depends_on:
426:       postgres:
427:         condition: service_healthy
428:       redis:
429:         condition: service_healthy
430:       kafka:
```

#### Automated source search

```text
services/notification-service/src/app.module.ts:13: imports: [
services/notification-service/src/main.ts:26: await app.listen(config.port);
services/notification-service/src/main.ts:27: logger.info(`${config.serviceName} listening on port ${config.port}`, { event: 'service.started' });
services/notification-service/src/config/app-config.ts:5: port: number;
services/notification-service/src/config/app-config.ts:20: port: parseInt(process.env.PORT || '3011', 10),
services/notification-service/src/config/config.module.ts:12: exports: [APP_CONFIG],
services/notification-service/src/controllers/health.controller.spec.ts:30: // The connection error (host, port) must not reach whoever polls the probe.
services/notification-service/src/database/typeorm.config.spec.ts:53: it('exposes exactly one default DataSource export for the migration CLI', () => {
services/notification-service/src/modules/notifications.module.ts:9: imports: [TypeOrmModule.forFeature([Notification])],
services/notification-service/src/modules/notifications.module.ts:12: exports: [NotificationsService],
```

---
