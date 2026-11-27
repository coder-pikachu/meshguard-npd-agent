# ==============================================================================
# MeshGuard NPD — Google Cloud Monitoring Dashboards, Log Metrics & Alerting SLOs
# ==============================================================================

resource "google_logging_metric" "physics_self_eval_interventions" {
  project     = var.project_id
  name        = "meshguard_${var.environment}_physics_self_eval_interventions"
  description = "Count of post-model deterministic physics self-evaluation hallucination interceptions."
  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${google_cloud_run_v2_service.agent_runtime.name}\" AND jsonPayload.event_type=\"physics_hallucination_blocked\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }

  depends_on = [
    google_project_service.required_apis,
    google_cloud_run_v2_service.agent_runtime,
  ]
}

resource "google_logging_metric" "hitl_ecn_releases" {
  project     = var.project_id
  name        = "meshguard_${var.environment}_hitl_ecn_releases"
  description = "Count of human-confirmed Engineering Change Notice (ECN) revision releases."
  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${google_cloud_run_v2_service.agent_runtime.name}\" AND jsonPayload.event_type=\"ecn_revision_released\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }

  depends_on = [
    google_project_service.required_apis,
    google_cloud_run_v2_service.agent_runtime,
  ]
}

resource "google_logging_metric" "feedback_thumbs_down" {
  project     = var.project_id
  name        = "meshguard_${var.environment}_feedback_thumbs_down"
  description = "Count of negative (thumbs-down) engineer feedback entries queued for golden eval curation."
  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${google_cloud_run_v2_service.agent_runtime.name}\" AND jsonPayload.event_type=\"studio_feedback_recorded\" AND jsonPayload.payload.rating=\"down\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }

  depends_on = [
    google_project_service.required_apis,
    google_cloud_run_v2_service.agent_runtime,
  ]
}

resource "google_monitoring_dashboard" "operational" {
  project = var.project_id

  dashboard_json = jsonencode({
    displayName = "MeshGuard NPD (${var.environment}) — Operational Telemetry & SLOs"

    mosaicLayout = {
      columns = 12

      tiles = [
        {
          xPos   = 0
          yPos   = 0
          width  = 6
          height = 4

          widget = {
            title = "Cloud Run Request Latency (P50 / P99)"

            xyChart = {
              dataSets = [
                {
                  legendTemplate = "P50 Latency"
                  plotType       = "LINE"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${google_cloud_run_v2_service.agent_runtime.name}\" AND metric.type=\"run.googleapis.com/request_latencies\""

                      aggregation = {
                        alignmentPeriod    = "60s"
                        perSeriesAligner   = "ALIGN_PERCENTILE_50"
                        crossSeriesReducer = "REDUCE_MEAN"
                      }
                    }
                  }
                },
                {
                  legendTemplate = "P99 Latency"
                  plotType       = "LINE"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${google_cloud_run_v2_service.agent_runtime.name}\" AND metric.type=\"run.googleapis.com/request_latencies\""

                      aggregation = {
                        alignmentPeriod    = "60s"
                        perSeriesAligner   = "ALIGN_PERCENTILE_99"
                        crossSeriesReducer = "REDUCE_MAX"
                      }
                    }
                  }
                }
              ]

              yAxis = {
                label = "Latency (ms)"
                scale = "LINEAR"
              }
            }
          }
        },
        {
          xPos   = 6
          yPos   = 0
          width  = 6
          height = 4

          widget = {
            title = "GenAI Token Usage by Model & Token Type"

            xyChart = {
              dataSets = [
                {
                  legendTemplate = "$${metric.labels.gen_ai_request_model} ($${metric.labels.gen_ai_token_type})"
                  plotType       = "STACKED_BAR"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "metric.type=\"workload.googleapis.com/gen_ai.client.token.usage\""

                      aggregation = {
                        alignmentPeriod    = "60s"
                        perSeriesAligner   = "ALIGN_RATE"
                        crossSeriesReducer = "REDUCE_SUM"
                        groupByFields      = ["metric.label.gen_ai_request_model", "metric.label.gen_ai_token_type"]
                      }
                    }
                  }
                }
              ]

              yAxis = {
                label = "Tokens / sec"
                scale = "LINEAR"
              }
            }
          }
        },
        {
          xPos   = 0
          yPos   = 4
          width  = 6
          height = 4

          widget = {
            title = "Deterministic Tool Call Error Rate"

            xyChart = {
              dataSets = [
                {
                  legendTemplate = "Tool Errors ($${metric.labels.gen_ai_tool_name})"
                  plotType       = "LINE"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "metric.type=\"workload.googleapis.com/meshguard.tool.errors\""

                      aggregation = {
                        alignmentPeriod    = "60s"
                        perSeriesAligner   = "ALIGN_RATE"
                        crossSeriesReducer = "REDUCE_SUM"
                        groupByFields      = ["metric.label.gen_ai_tool_name"]
                      }
                    }
                  }
                },
                {
                  legendTemplate = "Total Tool Calls ($${metric.labels.gen_ai_tool_name})"
                  plotType       = "LINE"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "metric.type=\"workload.googleapis.com/meshguard.tool.calls\""

                      aggregation = {
                        alignmentPeriod    = "60s"
                        perSeriesAligner   = "ALIGN_RATE"
                        crossSeriesReducer = "REDUCE_SUM"
                        groupByFields      = ["metric.label.gen_ai_tool_name"]
                      }
                    }
                  }
                }
              ]

              yAxis = {
                label = "Calls / sec"
                scale = "LINEAR"
              }
            }
          }
        },
        {
          xPos   = 6
          yPos   = 4
          width  = 6
          height = 4

          widget = {
            title = "Cloud Run Container CPU & Memory Utilization"

            xyChart = {
              dataSets = [
                {
                  legendTemplate = "CPU Utilization (P95)"
                  plotType       = "LINE"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${google_cloud_run_v2_service.agent_runtime.name}\" AND metric.type=\"run.googleapis.com/container/cpu/utilizations\""

                      aggregation = {
                        alignmentPeriod    = "60s"
                        perSeriesAligner   = "ALIGN_PERCENTILE_95"
                        crossSeriesReducer = "REDUCE_MEAN"
                      }
                    }
                  }
                },
                {
                  legendTemplate = "Memory Utilization (P95)"
                  plotType       = "LINE"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${google_cloud_run_v2_service.agent_runtime.name}\" AND metric.type=\"run.googleapis.com/container/memory/utilizations\""

                      aggregation = {
                        alignmentPeriod    = "60s"
                        perSeriesAligner   = "ALIGN_PERCENTILE_95"
                        crossSeriesReducer = "REDUCE_MEAN"
                      }
                    }
                  }
                }
              ]

              yAxis = {
                label = "Utilization Ratio"
                scale = "LINEAR"
              }
            }
          }
        },
        {
          xPos   = 0
          yPos   = 8
          width  = 12
          height = 4

          widget = {
            title = "Estimated GenAI LLM Spend (USD)"

            xyChart = {
              dataSets = [
                {
                  legendTemplate = "$${metric.labels.gen_ai_request_model}"
                  plotType       = "STACKED_AREA"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "metric.type=\"workload.googleapis.com/meshguard.estimated_cost_usd\""

                      aggregation = {
                        alignmentPeriod    = "300s"
                        perSeriesAligner   = "ALIGN_SUM"
                        crossSeriesReducer = "REDUCE_SUM"
                        groupByFields      = ["metric.label.gen_ai_request_model"]
                      }
                    }
                  }
                }
              ]

              yAxis = {
                label = "Estimated USD / 5m"
                scale = "LINEAR"
              }
            }
          }
        }
      ]
    }
  })

  depends_on = [
    google_project_service.required_apis,
    google_cloud_run_v2_service.agent_runtime,
  ]
}

resource "google_monitoring_dashboard" "agent_quality" {
  project = var.project_id

  dashboard_json = jsonencode({
    displayName = "MeshGuard NPD (${var.environment}) — Agent Quality, Guardrails & HITL Governance"

    mosaicLayout = {
      columns = 12

      tiles = [
        {
          xPos   = 0
          yPos   = 0
          width  = 6
          height = 4

          widget = {
            title = "Security & Prompt-Injection Guardrail Block Rate"

            xyChart = {
              dataSets = [
                {
                  legendTemplate = "$${metric.labels.stage} / $${metric.labels.rule_code}"
                  plotType       = "STACKED_BAR"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "metric.type=\"workload.googleapis.com/meshguard.guardrail.blocks\""

                      aggregation = {
                        alignmentPeriod    = "300s"
                        perSeriesAligner   = "ALIGN_RATE"
                        crossSeriesReducer = "REDUCE_SUM"
                        groupByFields      = ["metric.label.stage", "metric.label.rule_code"]
                      }
                    }
                  }
                }
              ]

              yAxis = {
                label = "Blocks / sec"
                scale = "LINEAR"
              }
            }
          }
        },
        {
          xPos   = 6
          yPos   = 0
          width  = 6
          height = 4

          widget = {
            title = "Post-Model Physics Self-Eval Hallucination Interventions"

            xyChart = {
              dataSets = [
                {
                  legendTemplate = "Physics Self-Eval Corrections"
                  plotType       = "LINE"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type=\"cloud_run_revision\" AND metric.type=\"logging.googleapis.com/user/${google_logging_metric.physics_self_eval_interventions.name}\""

                      aggregation = {
                        alignmentPeriod    = "300s"
                        perSeriesAligner   = "ALIGN_SUM"
                        crossSeriesReducer = "REDUCE_SUM"
                      }
                    }
                  }
                }
              ]

              yAxis = {
                label = "Interventions / 5m"
                scale = "LINEAR"
              }
            }
          }
        },
        {
          xPos   = 0
          yPos   = 4
          width  = 6
          height = 4

          widget = {
            title = "HITL Governed ECN Release Count"

            xyChart = {
              dataSets = [
                {
                  legendTemplate = "Approved ECN Releases"
                  plotType       = "STACKED_BAR"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type=\"cloud_run_revision\" AND metric.type=\"logging.googleapis.com/user/${google_logging_metric.hitl_ecn_releases.name}\""

                      aggregation = {
                        alignmentPeriod    = "3600s"
                        perSeriesAligner   = "ALIGN_SUM"
                        crossSeriesReducer = "REDUCE_SUM"
                      }
                    }
                  }
                }
              ]

              yAxis = {
                label = "ECNs / hour"
                scale = "LINEAR"
              }
            }
          }
        },
        {
          xPos   = 6
          yPos   = 4
          width  = 6
          height = 4

          widget = {
            title = "Production Feedback Thumbs-Down Rate (Eval Flywheel Queue)"

            xyChart = {
              dataSets = [
                {
                  legendTemplate = "Thumbs-Down Feedback Rate"
                  plotType       = "LINE"

                  timeSeriesQuery = {
                    timeSeriesFilter = {
                      filter = "resource.type=\"cloud_run_revision\" AND metric.type=\"logging.googleapis.com/user/${google_logging_metric.feedback_thumbs_down.name}\""

                      aggregation = {
                        alignmentPeriod    = "300s"
                        perSeriesAligner   = "ALIGN_RATE"
                        crossSeriesReducer = "REDUCE_SUM"
                      }
                    }
                  }
                }
              ]

              yAxis = {
                label = "Thumbs-Down / sec"
                scale = "LINEAR"
              }
            }
          }
        }
      ]
    }
  })

  depends_on = [
    google_project_service.required_apis,
    google_cloud_run_v2_service.agent_runtime,
    google_logging_metric.physics_self_eval_interventions,
    google_logging_metric.hitl_ecn_releases,
    google_logging_metric.feedback_thumbs_down,
  ]
}

resource "google_monitoring_alert_policy" "high_error_rate" {
  project      = var.project_id
  display_name = "MeshGuard NPD (${var.environment}) — High 5xx or Tool Error Rate"
  combiner     = "OR"
  enabled      = true

  documentation {
    content   = "Cloud Run 5xx response rate or MeshGuard deterministic CAD/physics tool error rate breached SLO threshold. Inspect Cloud Logging (`event_type=\"tool_actual_outcome\"`) and OpenTelemetry traces."
    mime_type = "text/markdown"
  }

  conditions {
    display_name = "Cloud Run 5xx Error Rate > 0.05 req/s (5m)"

    condition_threshold {
      filter          = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${google_cloud_run_v2_service.agent_runtime.name}\" AND metric.type=\"run.googleapis.com/request_count\" AND metric.labels.response_code_class=\"5xx\""
      duration        = "300s"
      comparison      = "COMPARISON_GT"
      threshold_value = 0.05

      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_RATE"
        cross_series_reducer = "REDUCE_SUM"
      }

      trigger {
        count = 1
      }
    }
  }

  conditions {
    display_name = "MeshGuard Deterministic Tool Error Rate > 0.10 errors/s (5m)"

    condition_threshold {
      filter          = "metric.type=\"workload.googleapis.com/meshguard.tool.errors\""
      duration        = "300s"
      comparison      = "COMPARISON_GT"
      threshold_value = 0.10

      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_RATE"
        cross_series_reducer = "REDUCE_SUM"
      }

      trigger {
        count = 1
      }
    }
  }

  alert_strategy {
    auto_close = "1800s"
  }

  user_labels = {
    environment = var.environment
    service     = "meshguard-npd-agent"
    slo_domain  = "reliability"
  }

  depends_on = [
    google_project_service.required_apis,
    google_cloud_run_v2_service.agent_runtime,
  ]
}

resource "google_monitoring_alert_policy" "high_latency" {
  project      = var.project_id
  display_name = "MeshGuard NPD (${var.environment}) — High P95 Request Latency (> 15s)"
  combiner     = "OR"
  enabled      = true

  documentation {
    content   = "MeshGuard NPD Cloud Run P95 request latency exceeded 15 seconds (15000 ms) over a 5-minute window. Audit Gemini model latency (`gen_ai.client.operation.duration`), STL mesh size, and Cloud SQL session store connections."
    mime_type = "text/markdown"
  }

  conditions {
    display_name = "Cloud Run P95 Request Latency > 15000 ms (5m)"

    condition_threshold {
      filter          = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${google_cloud_run_v2_service.agent_runtime.name}\" AND metric.type=\"run.googleapis.com/request_latencies\""
      duration        = "300s"
      comparison      = "COMPARISON_GT"
      threshold_value = 15000

      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_PERCENTILE_95"
        cross_series_reducer = "REDUCE_MAX"
      }

      trigger {
        count = 1
      }
    }
  }

  alert_strategy {
    auto_close = "1800s"
  }

  user_labels = {
    environment = var.environment
    service     = "meshguard-npd-agent"
    slo_domain  = "latency"
  }

  depends_on = [
    google_project_service.required_apis,
    google_cloud_run_v2_service.agent_runtime,
  ]
}
