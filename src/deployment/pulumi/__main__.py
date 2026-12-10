"""Reminisce on GKE: `pulumi up` creates or updates the cluster and every workload.

Run from this folder (src/deployment/pulumi) with the stack `prod`; see README.md here.
"""

import pulumi

import cluster
import settings
import workloads

s = settings.load()
gke, pool = cluster.create_cluster(s)
k8s_provider = cluster.provider(gke, pool)
out = workloads.create_workloads(s, k8s_provider, gke)

pulumi.export("cluster", gke.name)
pulumi.export("zone", s.zone)
pulumi.export("node_pool", pool.name)
pulumi.export("frontend_url", out["frontend_url"])
pulumi.export("namespace", out["namespace"])
pulumi.export("image_tag", s.image_tag)
pulumi.export("kubeconfig", pulumi.Output.secret(cluster.kubeconfig(gke)))
