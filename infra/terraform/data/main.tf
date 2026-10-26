# Stack data (architecture: Terraform: bốn stack): the data lake bucket, one ECR repository per
# image, and AWS Budgets alerts. Applied once and never destroyed during the term: the lake is the
# source of truth (D-042) and outlives every cluster.
#
#   terraform init -backend-config=bucket=<state bucket>   (make aws-data does this)

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  backend "s3" {
    key          = "data/terraform.tfstate"
    region       = "us-east-1"
    use_lockfile = true
  }
}

variable "region" {
  description = "AWS region (D-034)"
  type        = string
  default     = "us-east-1"
}

variable "images" {
  description = "One ECR repository each; backend and web come with milestone 11"
  type        = list(string)
  default     = ["sim-worker", "spark-jobs", "trainer", "policy-service"]
}

variable "keep_images" {
  description = "Images kept per repository; older ones expire (ECR storage is billed)"
  type        = number
  default     = 5
}

variable "budget_email" {
  description = "Address of the budget alerts; passed as TF_VAR_budget_email, never committed"
  type        = string
}

variable "budget_alerts_usd" {
  description = "Alert when the month's cost before credits passes each amount (architecture: Ngân sách)"
  type        = list(number)
  default     = [50, 100, 150]
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "intellilight", stack = "data" }
  }
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "lake" {
  bucket = "intellilight-lake-${data.aws_caller_identity.current.account_id}"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "lake" {
  bucket                  = aws_s3_bucket.lake.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# The s3a magic committer and aborted runs leave incomplete multipart uploads, billed until gone
resource "aws_s3_bucket_lifecycle_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_ecr_repository" "image" {
  for_each             = toset(var.images)
  name                 = "intellilight/${each.value}"
  image_tag_mutability = "MUTABLE" # a -dirty tag is pushed again after a fix
}

resource "aws_ecr_lifecycle_policy" "image" {
  for_each   = aws_ecr_repository.image
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep the last ${var.keep_images} images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = var.keep_images }
      action       = { type = "expire" }
    }]
  })
}

# Credits pay the bill, so the budget counts cost before credits; otherwise it never alerts
resource "aws_budgets_budget" "monthly" {
  name         = "intellilight-monthly"
  budget_type  = "COST"
  limit_amount = tostring(max(var.budget_alerts_usd...) + 50)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_types {
    include_credit = false
    include_refund = false
  }

  dynamic "notification" {
    for_each = var.budget_alerts_usd
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "ABSOLUTE_VALUE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.budget_email]
    }
  }
}

output "lake_bucket" {
  value = aws_s3_bucket.lake.bucket
}

output "lake_url" {
  value = "s3://${aws_s3_bucket.lake.bucket}"
}

output "registry" {
  description = "Prefix of the image names in the Helm values (images.registry)"
  value       = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.region}.amazonaws.com/"
}
