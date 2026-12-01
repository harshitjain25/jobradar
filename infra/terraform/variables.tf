variable "project" {
  description = "Prefix for every resource name."
  type        = string
  default     = "jobradar"
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "allowed_cidr" {
  description = "Who may open the dashboard, as a CIDR. Use your own IP: \"203.0.113.7/32\"."
  type        = string
  validation {
    condition     = var.allowed_cidr != "0.0.0.0/0"
    error_message = "The dashboard holds your resume and applications. Do not open it to the whole internet."
  }
}

variable "anthropic_api_key" {
  description = "Claude API key. Stored in Secrets Manager, never in a task definition."
  type        = string
  sensitive   = true
}

variable "budget_email" {
  description = "Where to send the alert when the monthly bill passes the budget."
  type        = string
}

variable "monthly_budget_usd" {
  type    = number
  default = 25
}

variable "image_tag" {
  description = "Tag of the images in ECR to run (the deploy workflow pushes the git SHA)."
  type        = string
  default     = "latest"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "kafka_instance_type" {
  type    = string
  default = "t4g.small"
}

variable "collect_schedule" {
  description = "When the collector runs (EventBridge Scheduler syntax, UTC)."
  type        = string
  default     = "cron(0 11 * * ? *)" # every day at 11:00 UTC
}

variable "dbt_schedule" {
  description = "When the analytics tables are rebuilt. Keep it after the collector and worker finish."
  type        = string
  default     = "cron(0 13 * * ? *)" # two hours after the collector
}

variable "enrich_schedule" {
  description = "When the enrichment worker starts. Keep it after the collector has finished."
  type        = string
  default     = "cron(30 11 * * ? *)"
}
