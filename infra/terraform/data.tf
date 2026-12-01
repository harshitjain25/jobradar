# ---- S3: the raw data lake (replaces SeaweedFS from the local stack)

resource "aws_s3_bucket" "raw" {
  bucket_prefix = "${var.project}-raw-"
  force_destroy = true # so `terraform destroy` works; the data can be re-collected
}

resource "aws_s3_bucket_public_access_block" "raw" {
  bucket                  = aws_s3_bucket.raw.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "raw" {
  bucket = aws_s3_bucket.raw.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "raw" {
  bucket = aws_s3_bucket.raw.id
  rule {
    id     = "cheaper-storage-for-old-snapshots"
    status = "Enabled"
    filter {}
    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }
    expiration {
      days = 365
    }
  }
}

# ---- RDS Postgres 16 (pgvector is available as an extension on RDS)

resource "random_password" "db" {
  length  = 32
  special = false
}

resource "aws_db_subnet_group" "main" {
  name_prefix = "${var.project}-"
  subnet_ids  = aws_subnet.public[*].id
}

resource "aws_db_instance" "main" {
  identifier_prefix       = "${var.project}-"
  engine                  = "postgres"
  engine_version          = "16"
  instance_class          = var.db_instance_class
  allocated_storage       = 20
  storage_type            = "gp3"
  storage_encrypted       = true
  db_name                 = "jobradar"
  username                = "jobradar"
  password                = random_password.db.result
  db_subnet_group_name    = aws_db_subnet_group.main.name
  vpc_security_group_ids  = [aws_security_group.db.id]
  publicly_accessible     = false
  backup_retention_period = 7
  skip_final_snapshot     = true
  apply_immediately       = true
}

# ---- Secrets Manager: tasks read these at start; they never appear in a task definition

resource "random_password" "api_token" {
  length  = 40
  special = false
}

resource "aws_secretsmanager_secret" "app" {
  name_prefix             = "${var.project}/app-"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "app" {
  secret_id = aws_secretsmanager_secret.app.id
  secret_string = jsonencode({
    POSTGRES_PASSWORD  = random_password.db.result
    ANTHROPIC_API_KEY  = var.anthropic_api_key
    JOBRADAR_API_TOKEN = random_password.api_token.result
  })
}
