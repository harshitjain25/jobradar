# An email when the month's bill is forecast to pass the budget, and again when it does.
resource "aws_budgets_budget" "monthly" {
  name         = "${var.project}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "TagKeyValue"
    values = [format("user:Project$%s", var.project)] # tag key "Project", value = the project name
  }

  dynamic "notification" {
    for_each = { FORECASTED = 100, ACTUAL = 100, ACTUAL_80 = 80 }
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = startswith(notification.key, "ACTUAL") ? "ACTUAL" : "FORECASTED"
      subscriber_email_addresses = [var.budget_email]
    }
  }
}
