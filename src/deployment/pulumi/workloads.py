"""Reminisce's workloads on the cluster: the same four images that run on Cloud Run.

    https://<ip>.sslip.io (Ingress + managed certificate)
        -> frontend -> api-service -> recall-service
                                   \\-> data-processor
    api-service, data-processor, db-migrate -> Cloud SQL (Auth Proxy sidecar on 127.0.0.1:5432)
    api-service, data-processor -> gs://<bucket>/runtime/{synthetic,cache} (FUSE, read-only)
    api-service, data-processor -> gs://<bucket>/uploads/ (new uploads, Cloud Storage API)

Every pod runs as the `reminisce` Kubernetes service account, which Workload Identity maps to
the reminisce-run Google service account (Cloud SQL client, bucket reader, log writer), the
same identity Cloud Run uses. Only frontend is reachable from outside the cluster.
"""

import hashlib
import json
from pathlib import Path

import pulumi
import pulumi_gcp as gcp
import pulumi_kubernetes as k8s

from settings import Settings

PORT = 8080  # every container listens here, as on Cloud Run
KSA = "reminisce"
REPO_ROOT = Path(__file__).resolve().parents[3]
# Same pinned image as the Cloud Run db-init job (src/deployment/scripts/common.sh).
PG_IMAGE = (
    "pgvector/pgvector:0.8.7-pg17-bookworm"
    "@sha256:7d0a41464797aeb9862dfdc0bbf1526b82cfd324cdd8036df19e3545f4a9ccb8"
)
PROXY_IMAGE = (
    "gcr.io/cloud-sql-connectors/cloud-sql-proxy:2.28.2"
    "@sha256:e2f76afa419dafa07229fdfe7dfaf5814f68c6e4b82658669ef187d90c9c55d0"
)
# The user each app image runs as (its Dockerfile's USER; nginx-unprivileged runs as 101).
# Numeric, so Kubernetes can enforce runAsNonRoot.
IMAGE_UID = {"frontend": 101, "api-service": 1000, "recall-service": 1000, "data-processor": 1000}
# init.sql only on an empty database, then every migration (each is idempotent); the same
# script as the Cloud Run db-init job.
MIGRATE_SCRIPT = (
    "set -e; "
    'if [ -n "$(psql -tAc "select to_regclass(\'public.families\')")" ]; '
    'then echo "schema already applied"; '
    'else psql -v ON_ERROR_STOP=1 -f /init/init.sql; echo "schema applied"; fi; '
    'for f in /init/m*.sql; do psql -v ON_ERROR_STOP=1 -f "$f"; echo "migration $f applied"; done'
)


def resources(cpu: str, memory: str, memory_limit: str) -> dict:
    """Requests sized from Cloud Run usage; a memory limit, no CPU limit (no throttling)."""
    return {"requests": {"cpu": cpu, "memory": memory}, "limits": {"memory": memory_limit}}


def proxy_sidecar(s: Settings) -> dict:
    """Cloud SQL Auth Proxy as a native sidecar (an init container that keeps running).

    The app containers start only after its startup probe passes, so the database is
    reachable on 127.0.0.1:5432 from their first request, and a Job still completes when
    its main container exits.
    """
    return {
        "name": "cloud-sql-proxy",
        "image": PROXY_IMAGE,
        "restart_policy": "Always",
        "args": [
            "--structured-logs",
            "--port=5432",
            "--health-check",
            "--http-address=0.0.0.0",
            "--http-port=9801",
            s.sql_connection,
        ],
        "startup_probe": {
            "http_get": {"path": "/startup", "port": 9801},
            "period_seconds": 2,
            "failure_threshold": 30,
        },
        "security_context": {"run_as_non_root": True, "allow_privilege_escalation": False},
        "resources": resources("50m", "64Mi", "256Mi"),
    }


def data_volumes(s: Settings) -> list[dict]:
    """The bucket's runtime/synthetic and runtime/cache, read-only, via Cloud Storage FUSE."""
    return [
        {
            "name": name,
            "csi": {
                "driver": "gcsfuse.csi.storage.gke.io",
                "read_only": True,
                "volume_attributes": {
                    "bucketName": s.bucket,
                    "mountOptions": f"implicit-dirs,only-dir={s.runtime_prefix}/{name}",
                },
            },
        }
        for name in ("synthetic", "cache")
    ]


DATA_MOUNTS = [
    {"name": "synthetic", "mount_path": "/data/synthetic", "read_only": True},
    {"name": "cache", "mount_path": "/data/cache", "read_only": True},
]
# The FUSE sidecar GKE injects defaults to 250m CPU / 256Mi; this app reads a few MB.
FUSE_ANNOTATIONS = {
    "gke-gcsfuse/volumes": "true",
    "gke-gcsfuse/cpu-request": "50m",
    "gke-gcsfuse/memory-request": "64Mi",
    "gke-gcsfuse/cpu-limit": "500m",
    "gke-gcsfuse/memory-limit": "512Mi",
}


def settings_env(s: Settings) -> dict[str, str]:
    """Environment shared by the Python services (reminisce_common.config.Settings).

    The same values as the Cloud Run deploy (deploy.sh settings_env), except:
    - the database host: the proxy sidecar on localhost instead of the Cloud Run unix socket;
    - uploads go to the bucket (STORAGE_BACKEND=gcs), because api-service and data-processor
      run in different pods with no shared disk (members of a private family may upload);
    - the session cookie is sent over HTTPS only (the Ingress serves HTTPS).
    """
    return {
        "POSTGRES_USER": s.db_user,
        "POSTGRES_DB": s.db_name,
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": "5432",
        "MOCK_MODELS": str(s.mock_models).lower(),
        "TRANSCRIBE_MODEL": s.transcribe_model,
        "VLM_MODEL": s.vlm_model,
        "EXTRACTION_MODEL": s.extraction_model,
        "EMBEDDING_MODEL": s.embedding_model,
        "SYNTHETIC_DIR": "/data/synthetic",
        "SYNTHETIC_SETS": s.synthetic_sets,
        "GENERATED_DIR": "/data/synthetic/generated",
        "REAL_DIR": "/data/raw/real",
        "REAL_DVC_FILE": "/data/raw/real.dvc",
        "CACHE_DIR": "/data/cache",
        "UPLOAD_DIR": "/tmp/uploads",
        "LOG_DIR": "/tmp/logs",
        "LOG_LEVEL": "INFO",
        "STORAGE_BACKEND": "gcs",
        "GCS_BUCKET": s.bucket,
        "GIT_COMMIT": s.image_tag,
        "GCP_PROJECT": s.project,
        "PUBLIC_DEMO": str(s.public_demo).lower(),
        "SESSION_COOKIE_SECURE": "true",
        "ADAPTIVE_START_LEVELS": s.adaptive_start_levels,
    }


def migration_files() -> dict[str, str]:
    """db/init.sql and db/migrations/*.sql, keyed by file name (the ConfigMap's data)."""
    files = {"init.sql": (REPO_ROOT / "db" / "init.sql").read_text()}
    for path in sorted((REPO_ROOT / "db" / "migrations").glob("*.sql")):
        files[path.name] = path.read_text()
    return files


def content_hash(files: dict[str, str]) -> str:
    """Short hash of the SQL files: a new migration gives the Job a new name, so it runs again."""
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    return digest[:8]


def http_probe(path: str, period: int, failures: int) -> dict:
    """An HTTP GET probe on the app port."""
    return {
        "http_get": {"path": path, "port": PORT},
        "period_seconds": period,
        "failure_threshold": failures,
        "timeout_seconds": 3,
    }


def deployment(
    name: str,
    s: Settings,
    env: dict,
    res: dict,
    provider: k8s.Provider,
    *,
    ns: str,
    health: str = "/health",
    database: bool = False,
    data: bool = False,
    secret: k8s.core.v1.Secret | None = None,
    secret_env: dict[str, k8s.core.v1.Secret] | None = None,
    service_annotations: dict | None = None,
    depends_on: list | None = None,
) -> tuple[k8s.apps.v1.Deployment, k8s.core.v1.Service]:
    """One service: a Deployment (rolling update, no downtime) and a ClusterIP Service on :80.

    Readiness uses the service's /health (api-service and data-processor also check the
    database there); liveness only checks that the port answers, so a paused database takes
    pods out of the load balancer without restarting them in a loop.
    """
    labels = {"app": name}
    env_list = [{"name": k, "value": v} for k, v in sorted(env.items())]
    if database and secret is not None:
        env_list.append(
            {
                "name": "POSTGRES_PASSWORD",
                "value_from": {"secret_key_ref": {"name": secret.metadata.name, "key": "password"}},
            }
        )
    for key, source in (secret_env or {}).items():  # the Secret's key is the variable's name
        ref = {"name": source.metadata.name, "key": key}
        env_list.append({"name": key, "value_from": {"secret_key_ref": ref}})
    container = {
        "name": name,
        "image": s.image(name),
        "ports": [{"container_port": PORT, "name": "http"}],
        "env": env_list,
        "resources": res,
        "startup_probe": http_probe(health, 5, 60),
        "readiness_probe": http_probe(health, 10, 3),
        "liveness_probe": {"tcp_socket": {"port": PORT}, "period_seconds": 20},
        # No root, no Linux capabilities, no privilege escalation: the apps need none of them.
        "security_context": {
            "allow_privilege_escalation": False,
            "run_as_non_root": True,
            "run_as_user": IMAGE_UID[name],
            "capabilities": {"drop": ["ALL"]},
        },
    }
    pod_spec: dict = {
        "service_account_name": KSA,
        # Workload Identity goes through the GKE metadata server, not a mounted token, and no
        # app talks to the Kubernetes API.
        "automount_service_account_token": False,
        "security_context": {"seccomp_profile": {"type": "RuntimeDefault"}},
        "containers": [container],
    }
    annotations: dict = {}
    if database:
        pod_spec["init_containers"] = [proxy_sidecar(s)]
    if data:
        container["volume_mounts"] = DATA_MOUNTS
        pod_spec["volumes"] = data_volumes(s)
        annotations = FUSE_ANNOTATIONS
    dep = k8s.apps.v1.Deployment(
        name,
        metadata={"name": name, "namespace": ns, "labels": labels},
        spec={
            "replicas": s.replicas[name],
            "selector": {"match_labels": labels},
            "strategy": {"rolling_update": {"max_surge": 1, "max_unavailable": 0}},
            "template": {
                "metadata": {"labels": labels, "annotations": annotations},
                "spec": pod_spec,
            },
        },
        opts=pulumi.ResourceOptions(provider=provider, depends_on=depends_on or []),
    )
    svc = k8s.core.v1.Service(
        name,
        metadata={
            "name": name,
            "namespace": ns,
            "labels": labels,
            "annotations": service_annotations or {},
        },
        spec={"selector": labels, "ports": [{"port": 80, "target_port": "http"}]},
        opts=pulumi.ResourceOptions(provider=provider),
    )
    return dep, svc


def model_uri(s: Settings) -> pulumi.Output[str]:
    """The recall model to serve: the pipeline's production pointer in the bucket.

    models/recall/production.json is written by the training pipeline's register step only
    when a model passes the evaluation gate, so a deploy always serves a model that passed it.
    `pulumi config set modelUri gs://...` overrides it.
    """
    override = pulumi.Config().get("modelUri")
    if override:
        return pulumi.Output.from_input(override)
    pointer = gcp.storage.get_bucket_object_content_output(
        bucket=s.bucket, name="models/recall/production.json"
    )
    return pointer.content.apply(lambda c: json.loads(c)["model_uri"])


def create_workloads(s: Settings, provider: k8s.Provider, cluster: gcp.container.Cluster) -> dict:
    """Namespace, identity, secret, migrations, the four services and the public IP."""
    opts = pulumi.ResourceOptions(provider=provider)
    ns = k8s.core.v1.Namespace(
        "reminisce", metadata={"name": s.namespace, "labels": {"app": "reminisce"}}, opts=opts
    ).metadata.name

    # Workload Identity: KSA reminisce/reminisce may act as reminisce-run.
    k8s.core.v1.ServiceAccount(
        KSA,
        metadata={
            "name": KSA,
            "namespace": ns,
            "annotations": {"iam.gke.io/gcp-service-account": s.run_sa_email},
        },
        opts=opts,
    )
    wi = gcp.serviceaccount.IAMMember(
        "reminisce-run-workload-identity",
        service_account_id=f"projects/{s.project}/serviceAccounts/{s.run_sa_email}",
        role="roles/iam.workloadIdentityUser",
        member=f"serviceAccount:{s.project}.svc.id.goog[{s.namespace}/{KSA}]",
        opts=pulumi.ResourceOptions(depends_on=[cluster]),
    )

    # The database password from Secret Manager (encrypted in the Pulumi state).
    # The access-only lookup: secretAccessor is enough (the metadata lookup would also need
    # secretmanager.versions.get, which CD's service account does not have).
    password = gcp.secretmanager.get_secret_version_access_output(secret="db-password").secret_data
    secret = k8s.core.v1.Secret(
        "db-password",
        metadata={"name": "db-password", "namespace": ns},
        string_data={"password": pulumi.Output.secret(password)},
        opts=opts,
    )

    # Schema migrations: a Job named after the SQL's hash runs once per change.
    files = migration_files()
    # A fixed name, so a change is a delete-then-create (not create-then-delete, which clashes).
    sql = k8s.core.v1.ConfigMap(
        "db-init",
        metadata={"name": "db-init", "namespace": ns},
        data=files,
        opts=pulumi.ResourceOptions(provider=provider, delete_before_replace=True),
    )
    migrate = k8s.batch.v1.Job(
        "db-migrate",
        metadata={"name": f"db-migrate-{content_hash(files)}", "namespace": ns},
        spec={
            "backoff_limit": 0,
            "template": {
                "metadata": {"labels": {"app": "db-migrate"}},
                "spec": {
                    "service_account_name": KSA,
                    "restart_policy": "Never",
                    "init_containers": [proxy_sidecar(s)],
                    "containers": [
                        {
                            "name": "psql",
                            "image": PG_IMAGE,
                            "command": ["sh", "-c", MIGRATE_SCRIPT],
                            "env": [
                                {"name": "PGHOST", "value": "127.0.0.1"},
                                {"name": "PGUSER", "value": s.db_user},
                                {"name": "PGDATABASE", "value": s.db_name},
                                {
                                    "name": "PGPASSWORD",
                                    "value_from": {
                                        "secret_key_ref": {"name": "db-password", "key": "password"}
                                    },
                                },
                            ],
                            "volume_mounts": [{"name": "init", "mount_path": "/init"}],
                            "resources": resources("50m", "64Mi", "256Mi"),
                        }
                    ],
                    "volumes": [{"name": "init", "config_map": {"name": "db-init"}}],
                },
            },
        },
        opts=pulumi.ResourceOptions(
            provider=provider, depends_on=[wi, secret, sql], delete_before_replace=True
        ),
    )

    common = settings_env(s)
    after = [wi, migrate]
    recall, _ = deployment(
        "recall-service",
        s,
        {
            "RECALL_PORT": str(PORT),
            "MODEL_URI": model_uri(s),
            "LOG_LEVEL": "INFO",
            "LOG_DIR": "/tmp/logs",
            "GIT_COMMIT": s.image_tag,
            "GCP_PROJECT": s.project,
        },
        resources("100m", "384Mi", "1Gi"),
        provider,
        ns=ns,
        depends_on=[wi],
    )
    processor, _ = deployment(
        "data-processor",
        s,
        {**common, "PROCESSOR_PORT": str(PORT), "STARTUP_BATCH": "false"},
        resources("100m", "768Mi", "2Gi"),
        provider,
        ns=ns,
        database=True,
        data=True,
        secret=secret,
        depends_on=after,
    )
    # Ask may call OpenAI from the public site, up to a daily limit; everything else stays mocked.
    live_ask, live_secret = {}, {}
    if s.chat_daily_limit > 0:
        key = gcp.secretmanager.get_secret_version_access_output(secret="openai-api-key")
        live_secret["OPENAI_API_KEY"] = k8s.core.v1.Secret(
            "openai-api-key",
            metadata={"name": "openai-api-key", "namespace": ns},
            string_data={"OPENAI_API_KEY": pulumi.Output.secret(key.secret_data)},
            opts=pulumi.ResourceOptions(provider=provider),
        )
        live_ask = {
            "MOCK_MODELS": "false",
            "PUBLIC_DEMO_CHAT_DAILY_LIMIT": str(s.chat_daily_limit),
        }
    api, _ = deployment(
        "api-service",
        s,
        {
            **common,
            "API_PORT": str(PORT),
            "PROCESSOR_URL": "http://data-processor",
            "PROCESSOR_AUDIENCE": "",  # in-cluster: no Cloud Run ID token
            "RECALL_SERVICE_URL": "http://recall-service",
            "RECALL_TIMEOUT_S": "10",
            "CHAT_MODEL": s.chat_model,
            **live_ask,
        },
        resources("200m", "768Mi", "1536Mi"),
        provider,
        ns=ns,
        database=True,
        data=True,
        secret=secret,
        secret_env=live_secret,
        depends_on=after,
    )
    frontend, _ = deployment(
        "frontend",
        s,
        {"API_UPSTREAM": "http://api-service"},
        resources("50m", "64Mi", "256Mi"),
        provider,
        ns=ns,
        health="/",
        # Container-native load balancing: the Ingress sends traffic straight to the pods.
        service_annotations={"cloud.google.com/neg": '{"ingress": true}'},
        depends_on=[api],
    )

    public = public_entry(s, provider, ns, frontend)
    return {
        "frontend_url": public["url"],
        "ip": public["ip"],
        "namespace": ns,
        "deployments": [d.metadata.name for d in (recall, processor, api, frontend)],
    }


def sslip_host(address: str) -> str:
    """A DNS name for a bare IP (sslip.io answers 1-2-3-4.sslip.io with 1.2.3.4).

    A Google-managed certificate needs a domain name, and the project has none; with a real
    domain, set `pulumi config set domain app.example.org` and point its A record at the IP.
    """
    return f"{address.replace('.', '-')}.sslip.io"


def public_entry(
    s: Settings, provider: k8s.Provider, ns: pulumi.Output, frontend: k8s.apps.v1.Deployment
) -> dict:
    """HTTPS in front of the frontend: a global static IP, a GKE Ingress (Google's external
    Application Load Balancer), a Google-managed certificate and an HTTP->HTTPS redirect.

    HTTPS matters beyond privacy: the session cookie is Secure, and browsers only allow the
    microphone (voice notes) on secure pages. The static IP keeps the URL, and the showcase QR
    code, the same across redeploys. The certificate takes 15-60 minutes to become active
    after the first deploy.
    """
    opts = pulumi.ResourceOptions(provider=provider)
    ip = gcp.compute.GlobalAddress("frontend-global-ip", name="reminisce-frontend")
    domain = pulumi.Config().get("domain")
    host = pulumi.Output.from_input(domain) if domain else ip.address.apply(sslip_host)
    k8s.apiextensions.CustomResource(
        "frontend-cert",
        api_version="networking.gke.io/v1",
        kind="ManagedCertificate",
        metadata={"name": "frontend-cert", "namespace": ns},
        spec={"domains": [host]},
        opts=opts,
    )
    k8s.apiextensions.CustomResource(
        "frontend-redirect",
        api_version="networking.gke.io/v1beta1",
        kind="FrontendConfig",
        metadata={"name": "frontend-redirect", "namespace": ns},
        spec={"redirectToHttps": {"enabled": True}},
        opts=opts,
    )
    k8s.networking.v1.Ingress(
        "frontend",
        metadata={
            "name": "frontend",
            "namespace": ns,
            "annotations": {
                "kubernetes.io/ingress.class": "gce",
                "kubernetes.io/ingress.global-static-ip-name": ip.name,
                "networking.gke.io/managed-certificates": "frontend-cert",
                "networking.gke.io/v1beta1.FrontendConfig": "frontend-redirect",
            },
        },
        spec={"default_backend": {"service": {"name": "frontend", "port": {"number": 80}}}},
        opts=pulumi.ResourceOptions(provider=provider, depends_on=[frontend]),
    )
    return {"url": host.apply(lambda h: f"https://{h}"), "ip": ip.address}
