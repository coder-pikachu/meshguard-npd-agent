output "service_url" {
  description = "HTTPS endpoint URL of the governed MeshGuard NPD Cloud Run v2 service."
  value       = google_cloud_run_v2_service.agent_runtime.uri
}

output "service_account_email" {
  description = "Email of the dedicated least-privilege MeshGuard NPD runtime Service Account."
  value       = google_service_account.agent_sa.email
}

output "artifacts_bucket_uri" {
  description = "Cloud Storage URI storing governed 1:1 mm STL revisions and ECN JSON packages."
  value       = google_storage_bucket.artifacts.url
}

output "cloudsql_connection_name" {
  description = "Cloud SQL PostgreSQL 15 instance connection name for ADK DatabaseSessionService."
  value       = google_sql_database_instance.session_db.connection_name
}

output "artifact_registry_repo_url" {
  description = "Docker repository URL in Google Cloud Artifact Registry."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.containers.repository_id}"
}

output "model_armor_template_uri" {
  description = "Google Cloud Model Armor template resource URI (empty when enable_model_armor is false)."
  value       = local.model_armor_template_uri
}
