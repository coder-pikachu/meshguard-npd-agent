variable "project_id" {
  description = "Target Google Cloud Project ID (injected via TF_VAR_project_id; never hardcoded)."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id)) && var.project_id != "your-gcp-project-id"
    error_message = "project_id must be a valid Google Cloud project ID and not a placeholder."
  }
}

variable "region" {
  description = "Google Cloud region for Cloud Run, Vertex AI, Cloud SQL, and Artifact Registry."
  type        = string
  default     = "us-central1"

  validation {
    condition     = can(regex("^[a-z]+-[a-z]+[0-9]$", var.region))
    error_message = "region must be a valid Google Cloud region (for example, us-central1)."
  }
}

variable "environment" {
  description = "Deployment environment tier (dev, staging, or prod)."
  type        = string
  default     = "prod"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod."
  }
}

variable "container_image" {
  description = "Immutable Artifact Registry container image URI for the MeshGuard NPD ADK server."
  type        = string

  validation {
    condition     = length(trimspace(var.container_image)) > 10 && can(regex("^[a-z0-9.-]+/.+:.+$|^[a-z0-9.-]+/.+@sha256:[a-f0-9]{64}$", var.container_image))
    error_message = "container_image must be a tagged or digest-pinned container image reference."
  }
}

variable "db_tier" {
  description = "Cloud SQL PostgreSQL 15 machine tier backing ADK DatabaseSessionService."
  type        = string
  default     = "db-f1-micro"

  validation {
    condition     = can(regex("^db-", var.db_tier))
    error_message = "db_tier must be a valid Cloud SQL tier starting with 'db-'."
  }
}

variable "enable_model_armor" {
  description = "Enable Google Cloud Model Armor prompt-injection screening on Vertex AI / Cloud Run."
  type        = bool
  default     = true
}

variable "memory_bank_id" {
  description = "Optional Vertex AI Agent Engine Memory Bank resource ID for cross-session recall."
  type        = string
  default     = ""
}

variable "vertex_location" {
  description = "Vertex AI publisher model location (defaults to 'global', required for Gemini 4 Neon/Hydrogen)."
  type        = string
  default     = "global"

  validation {
    condition     = var.vertex_location == "global" || can(regex("^[a-z]+-[a-z]+[0-9]$", var.vertex_location))
    error_message = "vertex_location must be 'global' or a valid Google Cloud region (for example, us-central1)."
  }
}

variable "secret_versions_provisioned" {
  description = "Set true only after out-of-band Secret Manager versions exist for meshguard-gemini-api-key and meshguard-db-password."
  type        = bool
  default     = false
}
