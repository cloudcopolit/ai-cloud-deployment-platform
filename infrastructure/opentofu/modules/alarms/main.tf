# Alarms in the customer's own account. They go on working while CloudPilot is away, and the
# customer can point the topic at their own systems as well.

# The messages hold names of alarms and numbers. A key of one's own costs $1 a month, because
# CloudWatch may not use the free one of SNS.
# trivy:ignore:AWS-0095
# trivy:ignore:AWS-0136
resource "aws_sns_topic" "this" { # nosemgrep: terraform.aws.security.aws-sns-topic-encrypted.aws-sns-topic-encrypted
  name              = "${var.name_prefix}-alarms"
  signature_version = 2 # SHA-256; CloudPilot accepts nothing older
}

resource "aws_sns_topic_subscription" "cloudpilot" {
  topic_arn                       = aws_sns_topic.this.arn
  protocol                        = "https"
  endpoint                        = var.endpoint
  endpoint_auto_confirms          = true
  confirmation_timeout_in_minutes = 5
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each = var.alarms

  alarm_name          = "${var.name_prefix}-${each.key}"
  alarm_description   = "Made by CloudPilot for this environment"
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = each.value.below ? "Minimum" : "Average"
  comparison_operator = each.value.below ? "LessThanThreshold" : "GreaterThanOrEqualToThreshold"
  threshold           = each.value.threshold
  period              = each.value.period
  evaluation_periods  = each.value.periods
  datapoints_to_alarm = each.value.needed
  treat_missing_data  = "notBreaching" # no visitors, no numbers
  alarm_actions       = [aws_sns_topic.this.arn]
  ok_actions          = [aws_sns_topic.this.arn]
}

resource "aws_cloudwatch_metric_alarm" "errors" {
  count = var.error_rate == null ? 0 : 1

  alarm_name          = "${var.name_prefix}-errors-site"
  alarm_description   = "Made by CloudPilot for this environment"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = var.error_rate.percent
  evaluation_periods  = 2
  datapoints_to_alarm = 2
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.this.arn]
  ok_actions          = [aws_sns_topic.this.arn]

  # with fewer visitors one error is already many percent
  metric_query {
    id          = "share"
    expression  = "IF(requests >= 20, errors, 0)"
    label       = "Answers with an error, in percent"
    return_data = true
  }

  dynamic "metric_query" {
    for_each = { errors = ["5xxErrorRate", "Average"], requests = ["Requests", "Sum"] }
    content {
      id = metric_query.key
      metric {
        namespace   = "AWS/CloudFront"
        metric_name = metric_query.value[0]
        stat        = metric_query.value[1]
        period      = 300
        dimensions  = { DistributionId = var.error_rate.distribution_id, Region = "Global" }
      }
    }
  }
}
