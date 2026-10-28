# Stack platform (architecture: Terraform: bốn stack): namespaces, the default gp3 StorageClass,
# the Cluster Autoscaler, Argo Workflows, the Spark Operator and kube-prometheus-stack. Applied
# right after cluster and destroyed before it (D-028). The AWS Load Balancer Controller comes with
# milestone 11 (Web); Strimzi runs Kafka for the streaming monitor (milestone 12).
#
# Argo and the Spark Operator take the values of kind (infra/local): EKS nodes carry the same
# intellilight.io/pool label, so one file serves both.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.38"
    }
  }
  backend "s3" {
    key          = "platform/terraform.tfstate"
    region       = "us-east-1"
    use_lockfile = true
  }
}

variable "region" {
  description = "AWS region (D-034)"
  type        = string
  default     = "us-east-1"
}

variable "cluster_name" {
  type    = string
  default = "intellilight"
}

variable "chart_versions" {
  type = map(string)
  default = {
    argo_workflows        = "2.0.14" # Argo Workflows v4.1.6, as kind (D-042)
    spark_operator        = "2.2.1"  # submission client Spark 3.5 (D-042)
    cluster_autoscaler    = "9.59.0"
    kube_prometheus_stack = "92.13.1"
    strimzi               = "1.3.0" # Kafka in KRaft mode for the streaming monitor (D-047)
  }
}

variable "cluster_autoscaler_image" {
  description = "The autoscaler minor follows the Kubernetes minor of the cluster"
  type        = string
  default     = "v1.36.1"
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "intellilight", stack = "platform", cluster = var.cluster_name }
  }
}

data "aws_eks_cluster" "main" {
  name = var.cluster_name
}

data "aws_eks_cluster_auth" "main" {
  name = var.cluster_name
}

locals {
  kube = {
    host                   = data.aws_eks_cluster.main.endpoint
    cluster_ca_certificate = base64decode(data.aws_eks_cluster.main.certificate_authority[0].data)
    token                  = data.aws_eks_cluster_auth.main.token
  }
  local_values = "${path.module}/../../local"
  on_system    = { "intellilight.io/pool" = "system" }
}

provider "kubernetes" {
  host                   = local.kube.host
  cluster_ca_certificate = local.kube.cluster_ca_certificate
  token                  = local.kube.token
}

provider "helm" {
  kubernetes = local.kube
}

resource "kubernetes_namespace_v1" "ns" {
  for_each = toset(["platform", "jobs", "serving", "observability"])
  metadata {
    name = each.value
  }
}

# EKS no longer marks gp2 as default; Postgres and Prometheus claim volumes from this class.
# Volumes are deleted with their claims (make aws-down deletes every PVC first, D-028).
resource "kubernetes_storage_class_v1" "gp3" {
  metadata {
    name        = "gp3"
    annotations = { "storageclass.kubernetes.io/is-default-class" = "true" }
  }
  storage_provisioner    = "ebs.csi.aws.com"
  reclaim_policy         = "Delete"
  volume_binding_mode    = "WaitForFirstConsumer"
  allow_volume_expansion = true
  parameters             = { type = "gp3", encrypted = "true" }
}

# Scales batch (and serving) from 0 and back (D-029); quick scale-down so an idle Spot node
# costs minutes, not the default 10
resource "helm_release" "cluster_autoscaler" {
  name       = "cluster-autoscaler"
  namespace  = "kube-system"
  repository = "https://kubernetes.github.io/autoscaler"
  chart      = "cluster-autoscaler"
  version    = var.chart_versions.cluster_autoscaler
  values = [yamlencode({
    cloudProvider = "aws"
    awsRegion     = var.region
    autoDiscovery = { clusterName = var.cluster_name }
    image         = { tag = var.cluster_autoscaler_image }
    rbac          = { serviceAccount = { create = true, name = "cluster-autoscaler" } }
    nodeSelector  = local.on_system
    extraArgs = {
      "balance-similar-node-groups"   = true
      "expander"                      = "least-waste"
      "scale-down-unneeded-time"      = "2m"
      "scale-down-delay-after-add"    = "2m"
      "skip-nodes-with-local-storage" = false
    }
  })]
}

resource "helm_release" "argo_workflows" {
  name       = "argo-workflows"
  namespace  = kubernetes_namespace_v1.ns["platform"].metadata[0].name
  repository = "https://argoproj.github.io/argo-helm"
  chart      = "argo-workflows"
  version    = var.chart_versions.argo_workflows
  values     = [file("${local.local_values}/argo-values.yaml")]
  timeout    = 600
}

resource "helm_release" "spark_operator" {
  name       = "spark-operator"
  namespace  = kubernetes_namespace_v1.ns["platform"].metadata[0].name
  repository = "https://kubeflow.github.io/spark-operator"
  chart      = "spark-operator"
  version    = var.chart_versions.spark_operator
  values     = [file("${local.local_values}/spark-operator-values.yaml")]
  timeout    = 600
  depends_on = [kubernetes_namespace_v1.ns]
}

# Strimzi runs Kafka for the streaming monitor in this namespace (milestone 12, D-033, D-047);
# the Kafka cluster itself comes with the chart when streaming.enabled is set for session 3.
resource "helm_release" "strimzi" {
  name       = "strimzi"
  namespace  = kubernetes_namespace_v1.ns["platform"].metadata[0].name
  repository = "https://strimzi.io/charts/"
  chart      = "strimzi-kafka-operator"
  version    = var.chart_versions.strimzi
  timeout    = 600
  depends_on = [kubernetes_namespace_v1.ns]
}

# Prometheus keeps the session on a gp3 volume; make export-metrics copies it to reports/ and S3
# before the cluster goes (D-028). Pods annotated prometheus.io/scrape (the Policy Service) are
# scraped too.
resource "helm_release" "kube_prometheus_stack" {
  name       = "kube-prometheus-stack"
  namespace  = kubernetes_namespace_v1.ns["observability"].metadata[0].name
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "kube-prometheus-stack"
  version    = var.chart_versions.kube_prometheus_stack
  timeout    = 900
  values = [yamlencode({
    alertmanager = { enabled = false }
    grafana = {
      nodeSelector = local.on_system
      persistence  = { enabled = false }
      # the chart's dashboard ConfigMap lives in platform (D-050)
      sidecar = { dashboards = { searchNamespace = "ALL" } }
    }
    kube-state-metrics = {
      nodeSelector = local.on_system
      # node pools and the generation/step labels of every pod, for node-hours and cost per step
      # (architecture: Nguồn số liệu)
      metricLabelsAllowlist = [
        "nodes=[eks.amazonaws.com/nodegroup,intellilight.io/pool]",
        "pods=[generation,step]",
      ]
    }
    prometheusOperator = {
      nodeSelector      = local.on_system
      admissionWebhooks = { patch = { nodeSelector = local.on_system } }
    }
    prometheus = {
      prometheusSpec = {
        nodeSelector   = local.on_system
        retention      = "2d"
        scrapeInterval = "15s"
        resources      = { requests = { cpu = "200m", memory = "1Gi" }, limits = { memory = "2Gi" } }
        storageSpec = {
          volumeClaimTemplate = {
            spec = {
              storageClassName = kubernetes_storage_class_v1.gp3.metadata[0].name
              accessModes      = ["ReadWriteOnce"]
              resources        = { requests = { storage = "10Gi" } }
            }
          }
        }
        additionalScrapeConfigs = [{
          job_name              = "annotated-pods"
          kubernetes_sd_configs = [{ role = "pod" }]
          relabel_configs = [
            { source_labels = ["__meta_kubernetes_pod_annotation_prometheus_io_scrape"], action = "keep", regex = "true" },
            { source_labels = ["__address__", "__meta_kubernetes_pod_annotation_prometheus_io_port"], action = "replace", regex = "([^:]+)(?::\\d+)?;(\\d+)", replacement = "$1:$2", target_label = "__address__" },
            { source_labels = ["__meta_kubernetes_pod_annotation_prometheus_io_path"], action = "replace", regex = "(.+)", target_label = "__metrics_path__" },
            { source_labels = ["__meta_kubernetes_namespace"], target_label = "namespace" },
            { source_labels = ["__meta_kubernetes_pod_name"], target_label = "pod" },
          ]
        }]
      }
    }
  })]
}

output "cluster_name" {
  value = var.cluster_name
}
