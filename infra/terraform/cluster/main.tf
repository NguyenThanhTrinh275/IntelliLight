# Stack cluster (architecture: Terraform: bốn stack, Node group, Namespace và quyền): a VPC with
# public subnets in two AZs and no NAT Gateway, EKS, the node groups system, batch and serving,
# the add-ons, and one IAM role per workload through EKS Pod Identity. Applied when working,
# destroyed after the session, after the platform stack (make aws-up / aws-down, D-028).

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  backend "s3" {
    key          = "cluster/terraform.tfstate"
    region       = "us-east-1"
    use_lockfile = true
  }
}

variable "region" {
  description = "AWS region (D-034)"
  type        = string
  default     = "us-east-1"
}

variable "state_bucket" {
  description = "Bucket of the bootstrap stack, to read the lake bucket from the data stack"
  type        = string
}

variable "name" {
  description = "Cluster name, also the tag that make aws-down checks for leftovers"
  type        = string
  default     = "intellilight"
}

variable "kubernetes_version" {
  type    = string
  default = "1.36" # as kind (D-042) and the milestone 4 smoke cluster
}

variable "az_ids" {
  description = "Two AZs that run the EKS control plane and every node type (milestone 4)"
  type        = list(string)
  default     = ["use1-az1", "use1-az2"]
}

variable "system_nodes" {
  description = "t3.large on-demand nodes of the system pool (architecture: 3 to 4)"
  type        = number
  default     = 3
}

variable "batch_max_nodes" {
  description = "Spot nodes of 8 vCPU; 4 fill the 32 vCPU Spot quota (milestone 4)"
  type        = number
  default     = 4
}

variable "serving_max_nodes" {
  description = "c6i.large on-demand nodes, only scaled up in measurement session 2 (D-030)"
  type        = number
  default     = 2
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "intellilight", stack = "cluster", cluster = var.name }
  }
}

data "terraform_remote_state" "data" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = "data/terraform.tfstate"
    region = var.region
  }
}

data "aws_availability_zones" "chosen" {
  filter {
    name   = "zone-id"
    values = var.az_ids
  }
}

locals {
  lake_bucket = data.terraform_remote_state.data.outputs.lake_bucket
  lake_arn    = "arn:aws:s3:::${local.lake_bucket}"
  azs         = sort(data.aws_availability_zones.chosen.names)
}

# --- Network: public subnets only, so nodes reach ECR, S3 and EKS without a NAT Gateway --------

resource "aws_vpc" "main" {
  cidr_block           = "10.40.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = var.name }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = var.name }
}

resource "aws_subnet" "public" {
  count                   = length(local.azs)
  vpc_id                  = aws_vpc.main.id
  availability_zone       = local.azs[count.index]
  cidr_block              = cidrsubnet(aws_vpc.main.cidr_block, 4, count.index)
  map_public_ip_on_launch = true
  tags = {
    Name                                = "${var.name}-public-${local.azs[count.index]}"
    "kubernetes.io/role/elb"            = "1"
    "kubernetes.io/cluster/${var.name}" = "shared"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
  tags = { Name = "${var.name}-public" }
}

resource "aws_route_table_association" "public" {
  count          = length(aws_subnet.public)
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# S3 traffic of the workers and Spark stays inside the VPC, free of charge
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.public.id]
  tags              = { Name = "${var.name}-s3" }
}

# --- EKS ----------------------------------------------------------------------------------------

data "aws_iam_policy_document" "assume" {
  for_each = { cluster = "eks.amazonaws.com", node = "ec2.amazonaws.com" }
  statement {
    actions = each.key == "cluster" ? ["sts:AssumeRole", "sts:TagSession"] : ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = [each.value]
    }
  }
}

resource "aws_iam_role" "cluster" {
  name_prefix        = "${var.name}-cluster-"
  assume_role_policy = data.aws_iam_policy_document.assume["cluster"].json
}

resource "aws_iam_role_policy_attachment" "cluster" {
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_eks_cluster" "main" {
  name     = var.name
  version  = var.kubernetes_version
  role_arn = aws_iam_role.cluster.arn

  vpc_config {
    subnet_ids              = aws_subnet.public[*].id
    endpoint_public_access  = true
    endpoint_private_access = true
  }

  access_config {
    authentication_mode                         = "API"
    bootstrap_cluster_creator_admin_permissions = true
  }

  depends_on = [aws_iam_role_policy_attachment.cluster]
}

resource "aws_iam_role" "node" {
  name_prefix        = "${var.name}-node-"
  assume_role_policy = data.aws_iam_policy_document.assume["node"].json
}

resource "aws_iam_role_policy_attachment" "node" {
  for_each = toset([
    "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy",
    "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy",
    "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly",
  ])
  role       = aws_iam_role.node.name
  policy_arn = each.value
}

locals {
  # The pool taint of the Helm chart (values.yaml: pools); system has none
  node_groups = {
    system = {
      instance_types = ["t3.large"] # unlimited CPU credits, the T3 default
      capacity_type  = "ON_DEMAND"
      min            = var.system_nodes
      max            = var.system_nodes + 1
      desired        = var.system_nodes
      taint          = null
    }
    batch = {
      instance_types = ["c6i.2xlarge", "c6a.2xlarge", "c5.2xlarge"]
      capacity_type  = "SPOT"
      min            = 0
      max            = var.batch_max_nodes
      desired        = 0
      taint          = "batch"
    }
    serving = {
      instance_types = ["c6i.large"] # not burstable (D-030)
      capacity_type  = "ON_DEMAND"
      min            = 0
      max            = var.serving_max_nodes
      desired        = 0
      taint          = "serving"
    }
  }
}

resource "aws_eks_node_group" "pool" {
  for_each        = local.node_groups
  cluster_name    = aws_eks_cluster.main.name
  node_group_name = each.key
  node_role_arn   = aws_iam_role.node.arn
  subnet_ids      = aws_subnet.public[*].id
  instance_types  = each.value.instance_types
  capacity_type   = each.value.capacity_type
  labels          = { "intellilight.io/pool" = each.key }

  scaling_config {
    desired_size = each.value.desired
    min_size     = each.value.min
    max_size     = each.value.max
  }

  dynamic "taint" {
    for_each = each.value.taint == null ? [] : [each.value.taint]
    content {
      key    = "intellilight.io/pool"
      value  = taint.value
      effect = "NO_SCHEDULE"
    }
  }

  lifecycle {
    ignore_changes = [scaling_config[0].desired_size] # the Cluster Autoscaler owns it
  }

  depends_on = [aws_iam_role_policy_attachment.node]
}

# Templates of the Cluster Autoscaler for groups at 0 nodes (D-029): it reads them from the ASG,
# and also asks eks:DescribeNodegroup; managed node groups do not copy their tags to the ASG
locals {
  ca_template_tags = merge([
    for pool, group in local.node_groups : merge(
      {
        "${pool}/label/eks.amazonaws.com/nodegroup" = { pool = pool, key = "k8s.io/cluster-autoscaler/node-template/label/eks.amazonaws.com/nodegroup", value = pool }
        "${pool}/label/intellilight.io/pool"        = { pool = pool, key = "k8s.io/cluster-autoscaler/node-template/label/intellilight.io/pool", value = pool }
      },
      group.taint == null ? {} : {
        "${pool}/taint" = { pool = pool, key = "k8s.io/cluster-autoscaler/node-template/taint/intellilight.io/pool", value = "${group.taint}:NoSchedule" }
      },
    ) if group.min == 0
  ]...)
}

resource "aws_autoscaling_group_tag" "ca_template" {
  for_each               = local.ca_template_tags
  autoscaling_group_name = aws_eks_node_group.pool[each.value.pool].resources[0].autoscaling_groups[0].name
  tag {
    key                 = each.value.key
    value               = each.value.value
    propagate_at_launch = false
  }
}

# default_tags stop at the node group: without this the instances of every pool, most of the
# bill, are missing from Cost Explorer by tag project (E6, D-050)
resource "aws_autoscaling_group_tag" "project" {
  for_each               = local.node_groups
  autoscaling_group_name = aws_eks_node_group.pool[each.key].resources[0].autoscaling_groups[0].name
  tag {
    key                 = "project"
    value               = "intellilight"
    propagate_at_launch = true
  }
}

# --- Add-ons ------------------------------------------------------------------------------------

resource "aws_eks_addon" "pod_identity" {
  cluster_name = aws_eks_cluster.main.name
  addon_name   = "eks-pod-identity-agent"
}

resource "aws_eks_addon" "ebs_csi" {
  cluster_name = aws_eks_cluster.main.name
  addon_name   = "aws-ebs-csi-driver"
  pod_identity_association {
    role_arn        = aws_iam_role.workload["ebs-csi"].arn
    service_account = "ebs-csi-controller-sa"
  }
  # Volumes carry the cluster tag, so make aws-down finds any it leaves (D-028)
  configuration_values = jsonencode({
    controller = { extraVolumeTags = { project = "intellilight", cluster = var.name } }
  })
  depends_on = [aws_eks_node_group.pool, aws_eks_addon.pod_identity]
}

# The HPA of the Policy Service needs resource metrics; kind has none (D-043)
resource "aws_eks_addon" "metrics_server" {
  cluster_name = aws_eks_cluster.main.name
  addon_name   = "metrics-server"
  depends_on   = [aws_eks_node_group.pool]
}

# --- One role per workload (architecture: Namespace và quyền) ------------------------------------
# Jobs read the whole lake and write only their own prefixes. The Policy Service reads models/
# and nothing else (invariant 9).

locals {
  read_all = ["static/", "scenarios/", "runs/", "bronze/", "silver/", "gold/", "models/", "checkpoints/", "reports/"]
  workloads = {
    workflow           = { namespace = "jobs", read = local.read_all, write = ["static/", "scenarios/", "runs/"] }
    sim-worker         = { namespace = "jobs", read = local.read_all, write = ["bronze/"] }
    spark              = { namespace = "jobs", read = concat(local.read_all, ["bench/"]), write = ["silver/", "gold/", "checkpoints/", "reports/final_test/", "bench/"] }
    trainer            = { namespace = "jobs", read = local.read_all, write = ["models/"] }
    policy-service     = { namespace = "serving", read = ["models/"], write = [] }
    live-simulator     = { namespace = "serving", read = local.read_all, write = ["bronze/live/", "scenarios/"] }
    backend            = { namespace = "platform", read = ["static/"], write = [] } # the map (D-046)
    cluster-autoscaler = { namespace = "kube-system", read = [], write = [] }
    ebs-csi            = { namespace = "kube-system", read = [], write = [] }
  }
}

data "aws_iam_policy_document" "pod_assume" {
  statement {
    actions = ["sts:AssumeRole", "sts:TagSession"]
    principals {
      type        = "Service"
      identifiers = ["pods.eks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "workload" {
  for_each           = local.workloads
  name_prefix        = "${var.name}-${each.key}-"
  assume_role_policy = data.aws_iam_policy_document.pod_assume.json
}

data "aws_iam_policy_document" "lake" {
  for_each = { for k, w in local.workloads : k => w if length(w.read) > 0 }

  statement {
    sid       = "List"
    actions   = ["s3:ListBucket", "s3:ListBucketMultipartUploads"]
    resources = [local.lake_arn]
    # Listing is narrowed only for a role that reads part of the lake; s3fs also lists a
    # directory by its name without the slash
    dynamic "condition" {
      for_each = each.value.read == local.read_all ? [] : [1]
      content {
        test     = "StringLike"
        variable = "s3:prefix"
        values   = flatten([for p in each.value.read : ["${p}*", trimsuffix(p, "/")]])
      }
    }
  }
  statement {
    sid       = "Read"
    actions   = ["s3:GetObject"]
    resources = [for p in each.value.read : "${local.lake_arn}/${p}*"]
  }
  dynamic "statement" {
    for_each = length(each.value.write) > 0 ? [1] : []
    content {
      sid       = "Write"
      actions   = ["s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"]
      resources = [for p in each.value.write : "${local.lake_arn}/${p}*"]
    }
  }
}

resource "aws_iam_role_policy" "lake" {
  for_each = data.aws_iam_policy_document.lake
  name     = "lake"
  role     = aws_iam_role.workload[each.key].id
  policy   = each.value.json
}

# The Cluster Autoscaler scales the groups of this cluster only, and reads the node group
# templates (D-029)
data "aws_iam_policy_document" "autoscaler" {
  statement {
    actions = [
      "autoscaling:DescribeAutoScalingGroups", "autoscaling:DescribeAutoScalingInstances",
      "autoscaling:DescribeLaunchConfigurations", "autoscaling:DescribeScalingActivities",
      "autoscaling:DescribeTags", "ec2:DescribeImages", "ec2:DescribeInstanceTypes",
      "ec2:DescribeLaunchTemplateVersions", "ec2:GetInstanceTypesFromInstanceRequirements",
      "eks:DescribeNodegroup",
    ]
    resources = ["*"]
  }
  statement {
    actions   = ["autoscaling:SetDesiredCapacity", "autoscaling:TerminateInstanceInAutoScalingGroup"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/k8s.io/cluster-autoscaler/${var.name}"
      values   = ["owned"]
    }
  }
}

resource "aws_iam_role_policy" "autoscaler" {
  name   = "autoscaler"
  role   = aws_iam_role.workload["cluster-autoscaler"].id
  policy = data.aws_iam_policy_document.autoscaler.json
}

resource "aws_iam_role_policy_attachment" "ebs_csi" {
  role       = aws_iam_role.workload["ebs-csi"].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy"
}

resource "aws_eks_pod_identity_association" "workload" {
  for_each        = { for k, w in local.workloads : k => w if k != "ebs-csi" }
  cluster_name    = aws_eks_cluster.main.name
  namespace       = each.value.namespace
  service_account = each.key
  role_arn        = aws_iam_role.workload[each.key].arn
}

output "cluster_name" {
  value = aws_eks_cluster.main.name
}

output "region" {
  value = var.region
}

output "lake_url" {
  value = "s3://${local.lake_bucket}"
}

output "kubeconfig_command" {
  value = "aws eks update-kubeconfig --region ${var.region} --name ${aws_eks_cluster.main.name} --alias ${var.name}"
}
