output "dashboard_url" {
  value = "http://${aws_lb.main.dns_name}"
}

output "ecr_repositories" {
  value = { for name, repo in aws_ecr_repository.repo : name => repo.repository_url }
}

output "raw_bucket" {
  value = aws_s3_bucket.raw.bucket
}

output "cluster" {
  value = aws_ecs_cluster.main.name
}

output "run_task_network" {
  description = "Paste into `aws ecs run-task --network-configuration` for one-off jobs."
  value       = "awsvpcConfiguration={subnets=[${join(",", aws_subnet.public[*].id)}],securityGroups=[${aws_security_group.app.id}],assignPublicIp=ENABLED}"
}
