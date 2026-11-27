locals {
  required_apis = [
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudtrace.googleapis.com",
    "dlp.googleapis.com",
    "modelarmor.googleapis.com",
    "monitoring.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "sqladmin.googleapis.com",
  ]

  agent_iam_roles = [
    "roles/aiplatform.user",
    "roles/cloudsql.client",
    "roles/cloudsql.instanceUser",
    "roles/cloudtrace.agent",
    "roles/dlp.user",
    "roles/logging.logWriter",
    "roles/modelarmor.user",
    "roles/monitoring.metricWriter",
    "roles/secretmanager.secretAccessor",
  ]

  model_armor_template_uri = var.enable_model_armor ? "projects/${var.project_id}/locations/${var.region}/templates/meshguard-armor-${var.environment}" : ""
}

resource "google_project_service" "required_apis" {
  for_each = toset(local.required_apis)

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_service_account" "agent_sa" {
  project      = var.project_id
  account_id   = "meshguard-agent-sa"
  display_name = "MeshGuard NPD Agent Runtime Service Account"
  description  = "Least-privilege identity for MeshGuard NPD ADK Cloud Run and Vertex AI runtime."

  depends_on = [google_project_service.required_apis]
}

resource "google_project_iam_member" "agent_sa_roles" {
  for_each = toset(local.agent_iam_roles)

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.agent_sa.email}"
}

resource "google_artifact_registry_repository" "containers" {
  project       = var.project_id
  location      = var.region
  repository_id = "meshguard-npd-${var.environment}"
  description   = "Container image registry for MeshGuard NPD ADK runtime releases."
  format        = "DOCKER"

  depends_on = [google_project_service.required_apis]
}

resource "google_storage_bucket" "artifacts" {
  project                     = var.project_id
  name                        = "${var.project_id}-meshguard-artifacts-${var.environment}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  versioning {
    enabled = true
  }

  depends_on = [google_project_service.required_apis]
}

resource "google_storage_bucket_iam_member" "agent_artifacts_access" {
  bucket = google_storage_bucket.artifacts.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.agent_sa.email}"
}

# Secret Manager resource shells only — secret payloads are provisioned out-of-band
# via CI/CD OIDC or `gcloud secrets versions add` (ZERO plaintext secret versions in HCL).
resource "google_secret_manager_secret" "gemini_api_key" {
  project   = var.project_id
  secret_id = "meshguard-gemini-api-key"

  replication {
    auto {}
  }

  depends_on = [google_project_service.required_apis]
}

resource "google_secret_manager_secret" "db_password" {
  project   = var.project_id
  secret_id = "meshguard-db-password"

  replication {
    auto {}
  }

  depends_on = [google_project_service.required_apis]
}

resource "google_sql_database_instance" "session_db" {
  project             = var.project_id
  name                = "meshguard-sessions-${var.environment}"
  region              = var.region
  database_version    = "POSTGRES_15"
  deletion_protection = true

  settings {
    tier              = var.db_tier
    availability_type = var.environment == "prod" ? "REGIONAL" : "ZONAL"
    disk_autoresize   = true
    disk_type         = "PD_SSD"

    database_flags {
      name  = "cloudsql.iam_authentication"
      value = "on"
    }

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
    }

    ip_configuration {
      ipv4_enabled = true
      ssl_mode     = "ENCRYPTED_ONLY"
    }
  }

  depends_on = [google_project_service.required_apis]
}

resource "google_sql_database" "sessions" {
  project  = var.project_id
  name     = "meshguard_sessions"
  instance = google_sql_database_instance.session_db.name
}

# Passwordless least-privilege Cloud SQL IAM service account principal (zero DB passwords in Terraform state).
resource "google_sql_user" "agent_db_user" {
  project  = var.project_id
  name     = trimsuffix(google_service_account.agent_sa.email, ".gserviceaccount.com")
  instance = google_sql_database_instance.session_db.name
  type     = "CLOUD_IAM_SERVICE_ACCOUNT"

  depends_on = [google_sql_database.sessions]
}

resource "google_cloud_run_v2_service" "agent_runtime" {
  project  = var.project_id
  name     = "meshguard-npd-agent-${var.environment}"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account  = google_service_account.agent_sa.email
    session_affinity = true
    timeout          = "300s"

    scaling {
      min_instance_count = var.environment == "prod" ? 1 : 0
      max_instance_count = 10
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.session_db.connection_name]
      }
    }

    containers {
      image = var.container_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "2"
          memory = "2Gi"
        }

        cpu_idle = false
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }

      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = "TRUE"
      }

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }

      # Defaults to "global" (required for Gemini 4 Neon/Hydrogen publisher models).
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.vertex_location
      }

      env {
        name  = "MESHGUARD_MEMORY_BANK_LOCATION"
        value = var.region
      }

      env {
        name  = "MESHGUARD_ARTIFACTS_BUCKET"
        value = google_storage_bucket.artifacts.name
      }

      env {
        name  = "MEMORY_BANK_ID"
        value = var.memory_bank_id
      }

      env {
        name  = "MODEL_ARMOR_TEMPLATE"
        value = local.model_armor_template_uri
      }

      env {
        name  = "MESHGUARD_ENABLE_CLOUD_DLP"
        value = "true"
      }

      env {
        name  = "MESHGUARD_OTEL_EXPORT_CLOUD_TRACE"
        value = "true"
      }

      env {
        name  = "MESHGUARD_SECRET_ID_GEMINI_KEY"
        value = google_secret_manager_secret.gemini_api_key.secret_id
      }

      # Mounted only after out-of-band secret payloads exist so initial `terraform apply` never fails on empty shells.
      dynamic "env" {
        for_each = var.secret_versions_provisioned ? [
          {
            name   = "GEMINI_API_KEY"
            secret = google_secret_manager_secret.gemini_api_key.secret_id
          },
          {
            name   = "MESHGUARD_DB_PASSWORD"
            secret = google_secret_manager_secret.db_password.secret_id
          },
        ] : []

        content {
          name = env.value.name
          value_source {
            secret_key_ref {
              secret  = env.value.secret
              version = "latest"
            }
          }
        }
      }

      # Pairs with `session_store.py` runtime `MESHGUARD_DB_PASSWORD` injection when secret versions are provisioned.
      env {
        name  = "MESHGUARD_SESSION_DB_URL"
        value = "postgresql+asyncpg://meshguard-agent@/${google_sql_database.sessions.name}?host=/cloudsql/${google_sql_database_instance.session_db.connection_name}"
      }

      startup_probe {
        initial_delay_seconds = 5
        timeout_seconds       = 5
        period_seconds        = 10
        failure_threshold     = 6

        http_get {
          path = "/list-apps"
          port = 8080
        }
      }

      liveness_probe {
        initial_delay_seconds = 15
        timeout_seconds       = 5
        period_seconds        = 30
        failure_threshold     = 3

        http_get {
          path = "/list-apps"
          port = 8080
        }
      }
    }
  }

  depends_on = [
    google_project_iam_member.agent_sa_roles,
    google_secret_manager_secret.gemini_api_key,
    google_secret_manager_secret.db_password,
    google_sql_database.sessions,
    google_sql_user.agent_db_user,
  ]
}
