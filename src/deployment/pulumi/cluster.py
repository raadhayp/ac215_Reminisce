"""The GKE cluster, its node pool, and a Kubernetes provider that talks to it.

A zonal Standard cluster (one zone; the GKE free tier covers one zonal cluster's management fee)
with a separately managed node pool, so the pool can be resized and autoscaled on its own:
the cluster autoscaler adds a node when pods do not fit and removes one when it is idle
(min_nodes..max_nodes). Workload Identity lets pods act as the reminisce-run service account
without a key file; the Cloud Storage FUSE CSI driver mounts the bucket's runtime data.

One-time setup that needs project-level IAM (APIs, the node service account and its roles) is
done by src/deployment/scripts/gke_setup.sh, not here, so CD can run this program with a
service account that cannot grant itself new roles.
"""

import pulumi
import pulumi_gcp as gcp
import pulumi_kubernetes as k8s

from settings import Settings

NODE_SA = "reminisce-gke-node"  # created by gke_setup.sh


def create_cluster(s: Settings) -> tuple[gcp.container.Cluster, gcp.container.NodePool]:
    """The cluster (default pool removed) and the reminisce node pool."""
    cluster = gcp.container.Cluster(
        "reminisce",
        name=s.cluster_name,
        location=s.zone,
        # GKE needs a default pool to create a cluster; it is deleted right away and replaced
        # by the managed pool below.
        remove_default_node_pool=True,
        initial_node_count=1,
        deletion_protection=False,
        release_channel={"channel": "REGULAR"},
        workload_identity_config={"workload_pool": f"{s.project}.svc.id.goog"},
        addons_config={"gcs_fuse_csi_driver_config": {"enabled": True}},
        resource_labels={"app": "reminisce"},
    )
    pool = gcp.container.NodePool(
        "reminisce-pool",
        name="reminisce-pool",
        cluster=cluster.name,
        location=s.zone,
        initial_node_count=s.min_nodes,
        autoscaling={"min_node_count": s.min_nodes, "max_node_count": s.max_nodes},
        management={"auto_repair": True, "auto_upgrade": True},
        node_config={
            "machine_type": s.machine_type,
            "disk_size_gb": 50,
            "disk_type": "pd-balanced",
            "service_account": f"{NODE_SA}@{s.project}.iam.gserviceaccount.com",
            "oauth_scopes": ["https://www.googleapis.com/auth/cloud-platform"],
            # Pods see the GKE metadata server, which hands out Workload Identity tokens.
            "workload_metadata_config": {"mode": "GKE_METADATA"},
            "labels": {"app": "reminisce"},
        },
        # The autoscaler changes the node count; do not fight it on the next deploy.
        opts=pulumi.ResourceOptions(ignore_changes=["initialNodeCount"]),
    )
    return cluster, pool


def kubeconfig(cluster: gcp.container.Cluster) -> pulumi.Output[str]:
    """A kubeconfig that authenticates with gke-gcloud-auth-plugin (no static credentials)."""
    return pulumi.Output.all(
        cluster.name, cluster.endpoint, cluster.master_auth.cluster_ca_certificate
    ).apply(
        lambda a: (
            f"""apiVersion: v1
kind: Config
clusters:
- name: {a[0]}
  cluster:
    server: https://{a[1]}
    certificate-authority-data: {a[2]}
contexts:
- name: {a[0]}
  context: {{cluster: {a[0]}, user: {a[0]}}}
current-context: {a[0]}
users:
- name: {a[0]}
  user:
    exec:
      apiVersion: client.authentication.k8s.io/v1beta1
      command: gke-gcloud-auth-plugin
      provideClusterInfo: true
      interactiveMode: Never
"""
        )
    )


def provider(cluster: gcp.container.Cluster, pool: gcp.container.NodePool) -> k8s.Provider:
    """Kubernetes provider for the workloads; waits for the node pool so pods can schedule."""
    return k8s.Provider(
        "gke",
        kubeconfig=kubeconfig(cluster),
        opts=pulumi.ResourceOptions(depends_on=[pool]),
    )
