# The daily run, started by EventBridge Scheduler:
#   11:00 UTC  collector   fetch every board, publish what changed to Kafka
#   11:30 UTC  enrich      drain the topic through Claude, then exit
#   13:00 UTC  dbt         rebuild the analytics tables

resource "aws_iam_role" "scheduler" {
  name_prefix = "${var.project}-sched-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "scheduler.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  name_prefix = "run-tasks-"
  role        = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Action    = "ecs:RunTask"
        Resource  = [for name in keys(local.schedules) : aws_ecs_task_definition.job[name].arn]
        Condition = { ArnEquals = { "ecs:cluster" = aws_ecs_cluster.main.arn } }
      },
      {
        Effect   = "Allow"
        Action   = "iam:PassRole"
        Resource = [aws_iam_role.execution.arn, aws_iam_role.task.arn]
      },
    ]
  })
}

locals {
  schedules = {
    collector = var.collect_schedule
    enrich    = var.enrich_schedule
    dbt       = var.dbt_schedule
  }
}

resource "aws_scheduler_schedule" "job" {
  for_each            = local.schedules
  name                = "${var.project}-${each.key}"
  schedule_expression = each.value
  flexible_time_window {
    mode = "OFF"
  }
  target {
    arn      = aws_ecs_cluster.main.arn
    role_arn = aws_iam_role.scheduler.arn
    ecs_parameters {
      task_definition_arn = aws_ecs_task_definition.job[each.key].arn
      launch_type         = "FARGATE"
      network_configuration {
        subnets          = aws_subnet.public[*].id
        security_groups  = [aws_security_group.app.id]
        assign_public_ip = true
      }
    }
    retry_policy {
      maximum_retry_attempts = 2
    }
  }
}
