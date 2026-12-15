# deployment/pulumi

The Pulumi program (Python) that runs Reminisce on Google Kubernetes Engine: the cluster, its
autoscaled node pool, and the same four images that run on Cloud Run. It is run through
[`../scripts/k8s.sh`](../scripts/k8s.sh) (`make k8s-*`), locally and in CD. The full guide is
[`docs/deployment.md`](../../../docs/deployment.md).

## Modules

| File | What it does |
|---|---|
| `settings.py` | Reads the stack config once into a frozen `Settings` (project, zone, bucket, image tag, node pool size, replicas, model IDs, ...). Every default matches the Cloud Run scripts (`../config.env.example`), so both deployments run the same images against the same Cloud SQL database and bucket |
| `cluster.py` | A zonal Standard cluster (REGULAR release channel, Workload Identity, the Cloud Storage FUSE CSI driver) whose default pool is removed, and the `reminisce-pool` node pool: `machineType` nodes, autoscaling `minNodes`..`maxNodes`, auto-repair and auto-upgrade, running as `reminisce-gke-node`. Also the kubeconfig (it authenticates with `gke-gcloud-auth-plugin`, no static credentials) and the Kubernetes provider, which waits for the node pool |
| `workloads.py` | Everything on the cluster: namespace `reminisce`; the Kubernetes service account mapped to `reminisce-run` by Workload Identity (and the IAM binding that allows it); the `db-password` Secret read from Secret Manager; a migration Job named after the hash of `db/init.sql` + `db/migrations/*.sql` (it runs again only when the SQL changes); Deployments and ClusterIP Services for recall-service, data-processor, api-service and frontend; a global static IP, a GKE Ingress, a Google-managed certificate and an HTTP to HTTPS redirect in front of the frontend |
| `__main__.py` | Wiring only: load settings, create the cluster, then the workloads, and export `cluster`, `zone`, `node_pool`, `frontend_url`, `namespace`, `image_tag` and `kubeconfig` (secret) |

How the pods are set up (all in `workloads.py`):

- **Database**: api-service, data-processor and the migration Job get the Cloud SQL Auth
  Proxy as a native sidecar on `127.0.0.1:5432`; the app starts after its startup probe passes.
- **Data**: api-service and data-processor mount `gs://<bucket>/runtime/{synthetic,cache}`
  read-only through Cloud Storage FUSE, at the same paths as locally. New uploads go to
  `gs://<bucket>/uploads/` (`STORAGE_BACKEND=gcs`), since the pods share no disk.
- **Model**: recall-service serves `MODEL_URI`, read at deploy time from
  `gs://<bucket>/models/recall/production.json` (written only when a model passes the
  pipeline's gate), unless `modelUri` is set.
- **Hardening**: non-root with a numeric uid, all capabilities dropped, no privilege escalation,
  RuntimeDefault seccomp, no mounted service-account token. Memory limits, no CPU limits.
- **Rollouts**: `maxSurge 1`, `maxUnavailable 0`, so an image change replaces pods without
  downtime. Readiness uses `/health` (`/` for the frontend); liveness only checks the port, so a paused database
  takes pods out of the load balancer without restarting them.

What the program does not do: enable APIs, create the node service account or grant any
project-level role. `../scripts/gke_setup.sh` (`make k8s-setup`) does that once, so CD can run
this program with a service account that cannot grant itself roles.

## Stack and config

One stack, `prod`. Its state is in our bucket (`gs://$GCS_BUCKET/pulumi`), not Pulumi Cloud,
and its secrets (the database password) are encrypted with the passphrase in the Secret
Manager secret `pulumi-passphrase`. `k8s.sh` sets `PULUMI_BACKEND_URL` and
`PULUMI_CONFIG_PASSPHRASE` from those, so a laptop and CD share one state with no extra
account. `Pulumi.prod.yaml` holds the committed config (`encryptionsalt` there is not a
secret).

| Key | Default | Use |
|---|---|---|
| `gcp:project` | (required; `reminisce-512220` in `Pulumi.prod.yaml`) | project |
| `gcp:region`, `gcp:zone` | `us-east1`, `us-east1-b` | Artifact Registry and Cloud SQL region; the cluster's zone |
| `reminisce:bucket` | (required) | runtime data, uploads, model pointer |
| `reminisce:imageTag` | the `IMAGE_TAG` environment variable (`k8s.sh` sets it to the commit) | image tag to deploy; one of the two must be set |
| `reminisce:replicas` | 1 for each service | per-Deployment replicas, an object such as `api-service: 2` under `reminisce:replicas` in `Pulumi.prod.yaml`; unlisted services keep 1 |
| `reminisce:modelUri` | from `production.json` | serve a specific model folder instead |
| `reminisce:domain` | `<ip>.sslip.io` | the certificate's domain; with a real domain, point its A record at the static IP |
| `reminisce:machineType` | `e2-standard-2` | node machine type |
| `reminisce:minNodes`, `reminisce:maxNodes` | 1, 3 | cluster autoscaler bounds |
| `reminisce:clusterName`, `reminisce:namespace` | `reminisce`, `reminisce` | names (`k8s.sh` assumes the defaults) |
| `reminisce:arRepo`, `sqlInstance`, `dbName`, `dbUser`, `runSa`, `runtimePrefix` | as in `config.env.example` | shared with the Cloud Run deployment |
| `reminisce:syntheticSets`, `publicDemo`, `mockModels`, `adaptiveStartLevels` | `seed,generated`, `true`, `true`, `zero` | app settings, as on Cloud Run |
| `reminisce:embeddingModel`, `transcribeModel`, `vlmModel`, `extractionModel`, `chatModel` | as in `.env.example` | model IDs |

## Commands

From the repo root (each reads `.env` and `src/deployment/config.env*` through `common.sh`):

```bash
make k8s-preview     # pulumi preview --diff
make k8s-up          # pulumi up at IMAGE_TAG (default: HEAD); refuses a tag that was never pushed
make k8s-down        # pulumi destroy (asks first; YES=1 skips the question)
```

To run `pulumi` directly (for example `pulumi stack output` or `pulumi config set`), set the
same environment `k8s.sh` does:

```bash
cd src/deployment/pulumi
export PULUMI_BACKEND_URL=gs://$GCS_BUCKET/pulumi PULUMI_CONFIG_PASSPHRASE="$(gcloud secrets versions access latest --secret pulumi-passphrase)"
pulumi stack select prod
```

## Tests

`tests/test_stack.py` runs the program against Pulumi's mocks (`pulumi.runtime.set_mocks`): no
cloud call, no state, no credentials. The mocks echo every resource's inputs and answer the two
lookups (the database password and the production model pointer) with fixed values; the tests
then check what was declared: settings defaults and overrides, the zonal cluster with Workload
Identity and FUSE, the kubeconfig, four Deployments at the commit's tag, the proxy and secret
only on database pods, read-only bucket mounts only on data pods, in-cluster service URLs, the
Workload Identity binding, the migration Job's name following the SQL, the HTTPS Ingress and
certificate, and unprivileged pods.

```bash
cd src/deployment/pulumi && uv run --frozen pytest     # 15 tests, 91% line coverage
```

`make test` and the CI `deployment` job run them (CI fails below 80%). `__main__.py` is not
covered: it only wires the tested modules together.

## Versions

`pulumi==3.280.0`, `pulumi-gcp==10.6.0`, `pulumi-kubernetes==4.35.2` (in `pyproject.toml`,
locked in `uv.lock`); the Pulumi CLI 3.280.0 in CD. Python 3.12, through uv
(`runtime.options.toolchain: uv` in `Pulumi.yaml`).
