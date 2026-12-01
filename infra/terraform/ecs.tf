# ---- Images

resource "aws_ecr_repository" "repo" {
  for_each             = toset(["app", "web"])
  name                 = "${var.project}-${each.key}"
  image_tag_mutability = "MUTABLE"
  force_delete         = true
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "repo" {
  for_each   = aws_ecr_repository.repo
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 10 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 10 }
      action       = { type = "expire" }
    }]
  })
}

# ---- Roles
# Execution role: what ECS itself needs to start a task (pull the image, read secrets, write logs).
# Task role: what our code may do once it runs (read and write the raw bucket, nothing else).

data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name_prefix        = "${var.project}-exec-"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "execution_secrets" {
  name_prefix = "read-app-secret-"
  role        = aws_iam_role.execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "secretsmanager:GetSecretValue"
      Resource = aws_secretsmanager_secret.app.arn
    }]
  })
}

resource "aws_iam_role" "task" {
  name_prefix        = "${var.project}-task-"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy" "task_s3" {
  name_prefix = "raw-bucket-"
  role        = aws_iam_role.task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:PutObject", "s3:GetObject"], Resource = "${aws_s3_bucket.raw.arn}/*" },
      { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.raw.arn },
    ]
  })
}

# ---- Cluster and shared container settings

resource "aws_ecs_cluster" "main" {
  name = var.project
  setting {
    name  = "containerInsights"
    value = "disabled" # costs extra; our own metrics go through OpenTelemetry
  }
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/${var.project}"
  retention_in_days = 14
}

locals {
  app_image = "${aws_ecr_repository.repo["app"].repository_url}:${var.image_tag}"
  web_image = "${aws_ecr_repository.repo["web"].repository_url}:${var.image_tag}"

  environment = [
    { name = "POSTGRES_HOST", value = aws_db_instance.main.address },
    { name = "POSTGRES_PORT", value = "5432" },
    { name = "POSTGRES_DB", value = "jobradar" },
    { name = "POSTGRES_USER", value = "jobradar" },
    { name = "KAFKA_BOOTSTRAP_SERVERS", value = "${aws_instance.kafka.private_ip}:9092" },
    { name = "S3_BUCKET_RAW", value = aws_s3_bucket.raw.bucket },
    { name = "AWS_REGION", value = var.region },
    { name = "EXTRACTION_MODEL", value = "claude-haiku-5-5" },
  ]
  secrets = [
    for key in ["POSTGRES_PASSWORD", "ANTHROPIC_API_KEY", "JOBRADAR_API_TOKEN"] :
    { name = key, valueFrom = "${aws_secretsmanager_secret.app.arn}:${key}::" }
  ]
  logs = { for name in ["api", "web", "collector", "enrich", "dbt", "migrate"] : name => {
    logDriver = "awslogs"
    options = {
      awslogs-group         = aws_cloudwatch_log_group.app.name
      awslogs-region        = var.region
      awslogs-stream-prefix = name
    }
  } }

  # One-off and scheduled jobs: the same image with a different command.
  jobs = {
    collector = { command = ["python", "-m", "ingestion.collector.run"], cpu = 512, memory = 1024 }
    # The worker drains the topic and exits. Running it only after each collection costs a few
    # cents a day; keeping it up all month would cost about as much as the database.
    enrich = {
      command = ["python", "-m", "enrichment.worker", "--until-idle", "--idle-seconds", "120"]
      cpu     = 1024, memory = 2048
    }
    migrate = { command = ["python", "-m", "common.migrate"], cpu = 256, memory = 512 }
    dbt = {
      command = ["sh", "-c", "cd analytics && dbt build --profiles-dir ."], cpu = 512, memory = 1024
    }
  }
}

# ---- The dashboard: web and API in ONE task, so they talk over localhost and only the
# web port is exposed. The API is never reachable from outside.

resource "aws_ecs_task_definition" "dashboard" {
  family                   = "${var.project}-dashboard"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 2048
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  runtime_platform {
    cpu_architecture        = "ARM64" # Graviton: about 20% cheaper than x86
    operating_system_family = "LINUX"
  }
  container_definitions = jsonencode([
    {
      name             = "api"
      image            = local.app_image
      essential        = true
      environment      = local.environment
      secrets          = local.secrets
      logConfiguration = local.logs["api"]
      healthCheck = {
        command     = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://localhost:8000/health')\""]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 30
      }
    },
    {
      name             = "web"
      image            = local.web_image
      essential        = true
      portMappings     = [{ containerPort = 3000, protocol = "tcp" }]
      environment      = [{ name = "API_URL", value = "http://localhost:8000" }]
      secrets          = [local.secrets[2]] # the API token only
      logConfiguration = local.logs["web"]
      dependsOn        = [{ containerName = "api", condition = "HEALTHY" }]
    },
  ])
}

resource "aws_ecs_task_definition" "job" {
  for_each                 = local.jobs
  family                   = "${var.project}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  runtime_platform {
    cpu_architecture        = "ARM64"
    operating_system_family = "LINUX"
  }
  container_definitions = jsonencode([{
    name             = each.key
    image            = local.app_image
    essential        = true
    command          = each.value.command
    environment      = local.environment
    secrets          = local.secrets
    logConfiguration = local.logs[each.key]
  }])
}

# ---- Load balancer and services

resource "aws_lb" "main" {
  name_prefix        = "jr-"
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id
}

resource "aws_lb_target_group" "web" {
  name_prefix = "jr-"
  port        = 3000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.main.id
  health_check {
    path    = "/"
    matcher = "200"
  }
  lifecycle {
    create_before_destroy = true
  }
}

# HTTP only, and only from your IP. For a public or shared deployment, add an ACM
# certificate and an HTTPS listener before anything else.
resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.web.arn
  }
}

resource "aws_ecs_service" "dashboard" {
  name            = "dashboard"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.dashboard.arn
  desired_count   = 1
  launch_type     = "FARGATE"
  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.app.id]
    assign_public_ip = true # needed to reach ECR and the Claude API without a NAT gateway
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.web.arn
    container_name   = "web"
    container_port   = 3000
  }
  deployment_circuit_breaker {
    enable   = true
    rollback = true # a release that never becomes healthy is rolled back automatically
  }
  depends_on = [aws_lb_listener.http]
}
