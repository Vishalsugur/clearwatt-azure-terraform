variable "subscription_id" {
  description = "Azure subscription ID. Leave null to use the ARM_SUBSCRIPTION_ID environment variable."
  type        = string
  default     = null
}

variable "location" {
  description = "Azure region. Student subscriptions allow only some regions; change it if westeurope is blocked."
  type        = string
  default     = "westeurope"
}

variable "name_suffix" {
  description = "Short unique suffix for globally unique names (storage accounts, function app), e.g. your initials + digits."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]{3,10}$", var.name_suffix))
    error_message = "name_suffix must be 3-10 lowercase letters or digits."
  }
}

variable "alert_email" {
  description = "Email address that receives failure alerts and budget warnings."
  type        = string
}

variable "bidding_zone" {
  description = "Day-ahead bidding zone. DE-LU data is CC BY 4.0 (Bundesnetzagentur | SMARD.de); check other zones first."
  type        = string
  default     = "DE-LU"
}

variable "sources" {
  description = "Price sources in the order they are tried: smard (Bundesnetzagentur) and energy-charts (Fraunhofer ISE)."
  type        = string
  default     = "smard,energy-charts"
}

variable "day_offset" {
  description = "0 = load today's delivery day, 1 = load tomorrow's (only after the auction results are out, about 13:00 CET)."
  type        = number
  default     = 0

  validation {
    condition     = contains([0, 1], var.day_offset)
    error_message = "day_offset must be 0 or 1."
  }
}

variable "price_min" {
  description = "Lowest valid price in EUR/MWh (the SDAC harmonised minimum clearing price). Update it if the limit changes."
  type        = number
  default     = -600
}

variable "price_max" {
  description = "Highest valid price in EUR/MWh (the SDAC harmonised maximum clearing price). Update it if the limit changes."
  type        = number
  default     = 4000
}

variable "schedule" {
  description = "NCRONTAB schedule in UTC (sec min hour day month weekday). Default: every day at 06:00 UTC."
  type        = string
  default     = "0 0 6 * * *"
}

variable "python_version" {
  description = "Python version for the Function App."
  type        = string
  default     = "3.11"
}

variable "create_budget" {
  description = "Create a monthly budget alert. Set to false if your subscription type does not support budgets."
  type        = bool
  default     = true
}

variable "monthly_budget" {
  description = "Monthly budget amount (in the subscription's billing currency)."
  type        = number
  default     = 5
}

variable "budget_start_date" {
  description = "First day of a month, ISO 8601, e.g. 2027-01-01T00:00:00Z. Must not be in the past."
  type        = string
  default     = "2027-01-01T00:00:00Z"
}

variable "tags" {
  description = "Tags added to every resource."
  type        = map(string)
  default = {
    project    = "clearwatt"
    managed_by = "terraform"
  }
}
