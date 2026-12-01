# Kafka on one small EC2 instance (KRaft mode, the same image as the local stack).
# Amazon MSK starts at roughly $150 a month; this is about $12. The trade-off is no
# replication: if the instance dies, messages not yet consumed are lost and the collector
# is re-run with --republish. That is acceptable here because the job boards are the source
# of truth and the consumer dedupes.

data "aws_ssm_parameter" "al2023_arm" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

resource "aws_iam_role" "kafka" {
  name_prefix = "${var.project}-kafka-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

# Lets you open a shell with Session Manager instead of opening SSH to the internet.
resource "aws_iam_role_policy_attachment" "kafka_ssm" {
  role       = aws_iam_role.kafka.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "kafka" {
  name_prefix = "${var.project}-kafka-"
  role        = aws_iam_role.kafka.name
}

resource "aws_instance" "kafka" {
  ami                    = data.aws_ssm_parameter.al2023_arm.value
  instance_type          = var.kafka_instance_type
  subnet_id              = aws_subnet.public[0].id
  vpc_security_group_ids = [aws_security_group.kafka.id]
  iam_instance_profile   = aws_iam_instance_profile.kafka.name

  metadata_options {
    http_tokens = "required"
  }
  root_block_device {
    volume_size = 30
    volume_type = "gp3"
    encrypted   = true
  }

  user_data = <<-EOT
    #!/bin/bash
    set -euxo pipefail
    dnf install -y docker
    systemctl enable --now docker
    TOKEN=$(curl -sX PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 60")
    IP=$(curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/local-ipv4)
    docker run -d --name kafka --restart unless-stopped -p 9092:9092 \
      -v /var/lib/kafka:/var/lib/kafka/data \
      -e KAFKA_NODE_ID=1 \
      -e KAFKA_PROCESS_ROLES=broker,controller \
      -e KAFKA_CONTROLLER_QUORUM_VOTERS=1@localhost:9093 \
      -e KAFKA_LISTENERS=PLAINTEXT://:9092,CONTROLLER://:9093 \
      -e KAFKA_ADVERTISED_LISTENERS=PLAINTEXT://$IP:9092 \
      -e KAFKA_LISTENER_SECURITY_PROTOCOL_MAP=PLAINTEXT:PLAINTEXT,CONTROLLER:PLAINTEXT \
      -e KAFKA_CONTROLLER_LISTENER_NAMES=CONTROLLER \
      -e KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1 \
      -e KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR=1 \
      -e KAFKA_TRANSACTION_STATE_LOG_MIN_ISR=1 \
      -e KAFKA_AUTO_CREATE_TOPICS_ENABLE=false \
      -e KAFKA_LOG_RETENTION_HOURS=720 \
      apache/kafka:3.8.0
    sleep 30
    for t in jobs.raw:6 jobs.enriched:6 jobs.dlq:1 applications.events:3; do
      docker exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 \
        --create --if-not-exists --topic "$${t%%:*}" --partitions "$${t##*:}" --replication-factor 1
    done
  EOT

  tags = { Name = "${var.project}-kafka" }
}
