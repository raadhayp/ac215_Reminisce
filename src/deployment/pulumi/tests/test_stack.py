"""The Pulumi program run against mocks: no cloud calls, every resource checked as declared.

pulumi.runtime.set_mocks replaces the engine, so each resource's inputs are recorded here and
the two lookups (the database password, the production model pointer) return fixed values.
"""

import json

import pulumi
import pytest

pulumi.runtime.set_all_config(
    {
        "gcp:project": "proj",
        "gcp:region": "us-east1",
        "gcp:zone": "us-east1-b",
        "reminisce:bucket": "bkt",
        "reminisce:imageTag": "abc1234",
        "reminisce:chatDailyLimit": "200",
        "reminisce:replicas": json.dumps({"api-service": 2}),
    }
)

CREATED: dict[str, dict] = {}  # "<type>::<name>" -> inputs


class Mocks(pulumi.runtime.Mocks):
    """Echo inputs as outputs; fill in the few outputs GCP would compute."""

    def new_resource(self, args: pulumi.runtime.MockResourceArgs):
        outputs = dict(args.inputs)
        if args.typ == "gcp:container/cluster:Cluster":
            outputs.update(endpoint="10.0.0.1", masterAuth={"clusterCaCertificate": "Q0E="})
        if args.typ == "gcp:compute/globalAddress:GlobalAddress":
            outputs["address"] = "34.1.2.3"
        CREATED[f"{args.typ}::{args.name}"] = outputs
        return [f"{args.name}-id", outputs]

    def call(self, args: pulumi.runtime.MockCallArgs):
        if args.token == "gcp:secretmanager/getSecretVersionAccess:getSecretVersionAccess":
            return {"secretData": "pw"}
        if args.token == "gcp:storage/getBucketObjectContent:getBucketObjectContent":
            return {"content": json.dumps({"model_uri": "gs://bkt/models/recall/mlp-x/"})}
        return {}


pulumi.runtime.set_mocks(Mocks(), project="reminisce", stack="prod", preview=False)

import cluster  # noqa: E402  (config and mocks must be set before the program runs)
import settings  # noqa: E402
import workloads  # noqa: E402

S = settings.load()
GKE, POOL = cluster.create_cluster(S)
OUT = workloads.create_workloads(S, cluster.provider(GKE, POOL), GKE)


def resource(typ: str, name: str) -> dict:
    return CREATED[f"{typ}::{name}"]


def deployment(name: str) -> dict:
    return resource("kubernetes:apps/v1:Deployment", name)


def pod(name: str) -> dict:
    return deployment(name)["spec"]["template"]["spec"]


def env(name: str) -> dict:
    """The app container's env as {name: value or valueFrom}."""
    container = pod(name)["containers"][0]
    return {e["name"]: e.get("value", e.get("valueFrom")) for e in container["env"]}


@pulumi.runtime.test
def test_settings_defaults_and_overrides():
    assert S.machine_type == "e2-standard-2"
    assert (S.min_nodes, S.max_nodes) == (1, 3)
    assert S.replicas == {
        "frontend": 1,
        "api-service": 2,
        "recall-service": 1,
        "data-processor": 1,
    }
    assert S.public_demo and S.mock_models
    assert S.image("api-service") == "us-east1-docker.pkg.dev/proj/reminisce/api-service:abc1234"
    assert S.sql_connection == "proj:us-east1:reminisce-pg"


@pulumi.runtime.test
def test_cluster_is_zonal_with_workload_identity_and_fuse():
    def check(_):
        c = resource("gcp:container/cluster:Cluster", "reminisce")
        assert c["location"] == "us-east1-b"
        assert c["removeDefaultNodePool"] is True
        assert c["workloadIdentityConfig"]["workloadPool"] == "proj.svc.id.goog"
        assert c["addonsConfig"]["gcsFuseCsiDriverConfig"]["enabled"] is True
        p = resource("gcp:container/nodePool:NodePool", "reminisce-pool")
        assert p["autoscaling"] == {"minNodeCount": 1, "maxNodeCount": 3}
        assert p["nodeConfig"]["workloadMetadataConfig"]["mode"] == "GKE_METADATA"
        node_sa = "reminisce-gke-node@proj.iam.gserviceaccount.com"
        assert p["nodeConfig"]["serviceAccount"] == node_sa

    return GKE.id.apply(check)


@pulumi.runtime.test
def test_kubeconfig_uses_the_gke_auth_plugin():
    def check(text):
        assert "server: https://10.0.0.1" in text
        assert "certificate-authority-data: Q0E=" in text
        assert "command: gke-gcloud-auth-plugin" in text

    return cluster.kubeconfig(GKE).apply(check)


@pulumi.runtime.test
def test_four_deployments_with_the_commit_tag():
    def check(names):
        assert sorted(names) == ["api-service", "data-processor", "frontend", "recall-service"]
        for name in names:
            image = pod(name)["containers"][0]["image"]
            assert image.endswith(f"/{name}:abc1234")
            assert pod(name)["serviceAccountName"] == "reminisce"
        assert deployment("api-service")["spec"]["replicas"] == 2
        strategy = deployment("frontend")["spec"]["strategy"]["rollingUpdate"]
        assert strategy == {"maxSurge": 1, "maxUnavailable": 0}

    return pulumi.Output.all(*OUT["deployments"]).apply(check)


@pulumi.runtime.test
def test_database_pods_get_the_proxy_and_the_secret():
    def check(_):
        for name in ("api-service", "data-processor"):
            sidecar = pod(name)["initContainers"][0]
            assert sidecar["name"] == "cloud-sql-proxy"
            assert sidecar["restartPolicy"] == "Always"  # native sidecar
            assert "proj:us-east1:reminisce-pg" in sidecar["args"]
            e = env(name)
            assert e["POSTGRES_HOST"] == "127.0.0.1"
            assert e["POSTGRES_PASSWORD"] == {
                "secretKeyRef": {"name": "db-password", "key": "password"}
            }
        for name in ("frontend", "recall-service"):
            assert "initContainers" not in pod(name)
            assert "POSTGRES_PASSWORD" not in env(name)

    return pulumi.Output.all(*OUT["deployments"]).apply(check)


@pulumi.runtime.test
def test_only_api_service_gets_the_openai_key_and_a_daily_limit():
    def check(_):
        e = env("api-service")
        assert e["OPENAI_API_KEY"] == {
            "secretKeyRef": {"name": "openai-api-key", "key": "OPENAI_API_KEY"}
        }
        assert (e["MOCK_MODELS"], e["PUBLIC_DEMO_CHAT_DAILY_LIMIT"]) == ("false", "200")
        for name in ("frontend", "recall-service", "data-processor"):
            assert "OPENAI_API_KEY" not in env(name)
        assert env("data-processor")["MOCK_MODELS"] == "true"

    return pulumi.Output.all(*OUT["deployments"]).apply(check)


@pulumi.runtime.test
def test_only_data_pods_mount_the_bucket_read_only():
    def check(_):
        for name in ("api-service", "data-processor"):
            annotations = deployment(name)["spec"]["template"]["metadata"]["annotations"]
            assert annotations["gke-gcsfuse/volumes"] == "true"
            vols = {v["name"]: v for v in pod(name)["volumes"]}
            assert vols["synthetic"]["csi"]["readOnly"] is True
            assert vols["cache"]["csi"]["volumeAttributes"] == {
                "bucketName": "bkt",
                "mountOptions": "implicit-dirs,only-dir=runtime/cache",
            }
        for name in ("frontend", "recall-service"):
            assert "volumes" not in pod(name)

    return pulumi.Output.all(*OUT["deployments"]).apply(check)


@pulumi.runtime.test
def test_service_wiring_inside_the_cluster():
    def check(_):
        api = env("api-service")
        assert api["PROCESSOR_URL"] == "http://data-processor"
        assert api["RECALL_SERVICE_URL"] == "http://recall-service"
        assert api["PROCESSOR_AUDIENCE"] == ""
        assert api["PUBLIC_DEMO"] == "true"
        assert env("data-processor")["STARTUP_BATCH"] == "false"
        assert env("frontend")["API_UPSTREAM"] == "http://api-service"
        assert env("recall-service")["MODEL_URI"] == "gs://bkt/models/recall/mlp-x/"
        # Uploads go to the bucket (no shared disk between pods); cookies need HTTPS.
        assert api["STORAGE_BACKEND"] == "gcs"
        assert api["SESSION_COOKIE_SECURE"] == "true"
        # Every Service is ClusterIP; only the Ingress is public.
        for name in ("api-service", "frontend", "recall-service", "data-processor"):
            assert "type" not in resource("kubernetes:core/v1:Service", name)["spec"]

    return pulumi.Output.all(*OUT["deployments"]).apply(check)


@pulumi.runtime.test
def test_workload_identity_binding():
    def check(_):
        b = resource("gcp:serviceaccount/iAMMember:IAMMember", "reminisce-run-workload-identity")
        assert b["role"] == "roles/iam.workloadIdentityUser"
        assert b["member"] == "serviceAccount:proj.svc.id.goog[reminisce/reminisce]"
        ksa = resource("kubernetes:core/v1:ServiceAccount", "reminisce")
        assert ksa["metadata"]["annotations"] == {
            "iam.gke.io/gcp-service-account": "reminisce-run@proj.iam.gserviceaccount.com"
        }

    return OUT["frontend_url"].apply(check)


@pulumi.runtime.test
def test_migration_job_is_named_after_the_sql():
    def check(_):
        files = workloads.migration_files()
        assert "init.sql" in files and any(n.startswith("m4") for n in files)
        job = resource("kubernetes:batch/v1:Job", "db-migrate")
        assert job["metadata"]["name"] == f"db-migrate-{workloads.content_hash(files)}"
        spec = job["spec"]["template"]["spec"]
        assert spec["restartPolicy"] == "Never"
        assert spec["initContainers"][0]["name"] == "cloud-sql-proxy"

    return OUT["frontend_url"].apply(check)


def test_content_hash_changes_with_the_sql():
    a = workloads.content_hash({"init.sql": "x"})
    assert a == workloads.content_hash({"init.sql": "x"})
    assert a != workloads.content_hash({"init.sql": "x", "m5.sql": "y"})
    assert len(a) == 8


@pulumi.runtime.test
def test_https_ingress_with_a_managed_certificate():
    def check(url):
        assert url == "https://34-1-2-3.sslip.io"
        ingress = resource("kubernetes:networking.k8s.io/v1:Ingress", "frontend")
        notes = ingress["metadata"]["annotations"]
        assert notes["kubernetes.io/ingress.global-static-ip-name"] == "reminisce-frontend"
        assert notes["networking.gke.io/managed-certificates"] == "frontend-cert"
        assert notes["networking.gke.io/v1beta1.FrontendConfig"] == "frontend-redirect"
        backend = ingress["spec"]["defaultBackend"]["service"]
        assert backend == {"name": "frontend", "port": {"number": 80}}
        cert = resource("kubernetes:networking.gke.io/v1:ManagedCertificate", "frontend-cert")
        assert cert["spec"] == {"domains": ["34-1-2-3.sslip.io"]}
        redirect = resource(
            "kubernetes:networking.gke.io/v1beta1:FrontendConfig", "frontend-redirect"
        )
        assert redirect["spec"] == {"redirectToHttps": {"enabled": True}}
        svc = resource("kubernetes:core/v1:Service", "frontend")["metadata"]["annotations"]
        assert svc == {"cloud.google.com/neg": '{"ingress": true}'}

    return OUT["frontend_url"].apply(check)


def test_sslip_host():
    assert workloads.sslip_host("136.108.1.2") == "136-108-1-2.sslip.io"


def test_image_tag_falls_back_to_the_environment(monkeypatch):
    monkeypatch.setenv("IMAGE_TAG", "fromenv")
    assert settings._require_env("IMAGE_TAG") == "fromenv"
    monkeypatch.delenv("IMAGE_TAG")
    with pytest.raises(ValueError, match="IMAGE_TAG"):
        settings._require_env("IMAGE_TAG")


@pulumi.runtime.test
def test_pods_run_unprivileged():
    """Every app container is non-root with no capabilities; pods use RuntimeDefault seccomp."""

    def check(names):
        for name in names:
            spec = pod(name)
            assert spec["automountServiceAccountToken"] is False
            assert spec["securityContext"] == {"seccompProfile": {"type": "RuntimeDefault"}}
            ctx = spec["containers"][0]["securityContext"]
            assert ctx["runAsNonRoot"] is True and ctx["capabilities"] == {"drop": ["ALL"]}
            assert ctx["runAsUser"] == (101 if name == "frontend" else 1000)
            assert ctx["allowPrivilegeEscalation"] is False
        sidecar = pod("api-service")["initContainers"][0]
        assert "@sha256:" in sidecar["image"]  # pinned by digest like every other image

    return pulumi.Output.all(*OUT["deployments"]).apply(check)
