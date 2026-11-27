# ==============================================================================
# MeshGuard NPD — Developer, Evaluation & AgentOps Automation Makefile
# Supports both local `.venv/bin/python` (local macOS/Linux workstation safe)
# and `uv run` in Linux / Docker / GitHub Actions CI environments.
# ==============================================================================

PY ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo uv run python; fi)
PYTEST ?= $(shell if [ -x .venv/bin/pytest ]; then echo .venv/bin/pytest; else echo uv run pytest; fi)
RUFF ?= $(shell if [ -x .venv/bin/ruff ]; then echo .venv/bin/ruff; else echo uv run ruff; fi)
ADK ?= $(shell if [ -x .venv/bin/adk ]; then echo .venv/bin/adk; else echo uv run adk; fi)

export MPLBACKEND := Agg
export PYTHONPATH := src

.PHONY: help setup demo-asset fetch-stls demo web studio test eval lint secret-scan tf-check adk-deploy deploy-cloud-run proxy-cloud-run

help:
	@echo "MeshGuard NPD — AgentOps Command Targets:"
	@echo "  make setup            Verify or provision Python 3.11 virtual environment"
	@echo "  make demo-asset       Generate synthetic flawed automotive STL (assets/bracket_rev_a.stl)"
	@echo "  make fetch-stls       Fetch real-world open-source automotive STL benchmarks into assets/"
	@echo "  make demo             Execute 6-stage deterministic terminal NPD walkthrough"
	@echo "  make web              Launch Google ADK interactive Web UI on http://127.0.0.1:8000"
	@echo "  make studio           Launch unified MeshGuard 3D Generative Studio + ADK server on :8080"
	@echo "  make test             Run full pytest unit, integration, and golden evaluation suite"
	@echo "  make eval             Run 28-case Golden Dataset CLI regression harness"
	@echo "  make lint             Run Ruff linter + strict T20 zero-print() gate on src/"
	@echo "  make secret-scan      Scan repository for hardcoded API keys, private keys, or secrets"
	@echo "  make tf-check         Validate Terraform formatting & HCL configuration (infra/terraform)"
	@echo "  make adk-deploy       Print/execute Google Cloud ADK & Agent Starter Pack deploy commands"
	@echo "  make deploy-cloud-run Build & deploy MeshGuard Studio container to Google Cloud Run"
	@echo "  make proxy-cloud-run  Start local IAM-authenticated proxy to live Cloud Run service"

setup:
	@if [ -x .venv/bin/python ]; then \
		$(PY) -c "import google.adk, pydantic, trimesh; print('MeshGuard .venv verified:', google.adk.__name__)"; \
	else \
		uv sync --dev; \
	fi

demo-asset:
	@$(PY) -c "import pathlib, subprocess, sys; \
	p = pathlib.Path('scripts/generate_demo_stl.py'); \
	subprocess.run([sys.executable, str(p)], check=True) if p.exists() else subprocess.run([sys.executable, 'scripts/run_demo_walkthrough.py', '--stage1-only'], check=True)"

fetch-stls:
	$(PY) scripts/fetch_real_world_stls.py

demo:
	$(PY) scripts/run_demo_walkthrough.py

web:
	$(ADK) web src --port 8000 --session_service_uri "$${MESHGUARD_SESSION_DB_URL:-sqlite:///./outputs/meshguard_sessions.db}"

studio:
	$(PY) -m uvicorn meshguard.server:app --host 127.0.0.1 --port $${PORT:-8080} --reload --reload-dir src

test:
	$(PYTEST) -q

eval:
	$(PY) scripts/run_evals.py --mode deterministic

lint:
	@if [ -x .venv/bin/ruff ]; then \
		.venv/bin/ruff check src scripts tests && .venv/bin/ruff check --select T20 src; \
	elif command -v ruff >/dev/null 2>&1; then \
		ruff check src scripts tests && ruff check --select T20 src; \
	else \
		$(PY) -c "import ast, pathlib, sys; \
		py_files = [p for root in ('src', 'scripts', 'tests') if pathlib.Path(root).exists() for p in pathlib.Path(root).rglob('*.py')]; \
		trees = [(p, ast.parse(p.read_text(encoding='utf-8'), filename=str(p))) for p in py_files]; \
		prints = [(str(p), n.lineno) for p, t in trees if str(p).startswith('src/') for n in ast.walk(t) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'print']; \
		assert not prints, f'T20 violation — raw print() found in src/: {prints}'; \
		print(f'AST syntax & T20 zero-print() gate passed across {len(py_files)} Python modules.')"; \
	fi

secret-scan:
	@$(PY) -c "import pathlib, re, sys; \
	roots = [pathlib.Path(p) for p in ('src', 'scripts', 'tests', 'infra', '.github', 'Dockerfile', 'Makefile', 'pyproject.toml') if pathlib.Path(p).exists()]; \
	files = [f for r in roots for f in ([r] if r.is_file() else r.rglob('*')) if f.is_file() and '__pycache__' not in f.parts and not f.name.endswith(('.pyc', '.stl', '.png', '.db'))]; \
	patterns = [ \
	    ('Google_API_Key', re.compile(r'AIza[0-9A-Za-z_\-]{35}')), \
	    ('Google_OAuth_Token', re.compile(r'ya29\.[0-9A-Za-z_\-\.]{25,}')), \
	    ('Private_Key_PEM', re.compile(r'-----BEGIN (?:RSA |EC )?PRIVATE KEY-----')), \
	    ('OpenAI_or_API_Secret_Key', re.compile(r'sk-[A-Za-z0-9_\-]{24,}')), \
	    ('GitHub_PAT', re.compile(r'ghp_[A-Za-z0-9]{30,}')), \
	    ('AWS_Access_Key_ID', re.compile(r'AKIA[0-9A-Z]{16}')), \
	    ('Plaintext_TF_Secret_Version', re.compile(r'resource\s+\"google_secret_manager_secret_version\"')), \
	]; \
	hits = []; \
	[hits.append((str(f), name, i)) for f in files if f.name not in ('pii_redactor.py', 'test_golden_evals.py', 'golden_dataset.json', 'run_demo_walkthrough.py', 'run_evals.py') and not f.name.startswith('test_') for i, line in enumerate(f.read_text(encoding='utf-8', errors='ignore').splitlines(), 1) for name, rx in patterns if rx.search(line)]; \
	tf_hits = [(str(f), 'Plaintext_TF_Secret_Version', i) for f in pathlib.Path('infra').rglob('*.tf') for i, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1) if 'google_secret_manager_secret_version' in line or 'secret_data' in line]; \
	all_hits = hits + tf_hits; \
	print(f'Secret scan passed across {len(files)} governed files (0 leaks).') if not all_hits else (print('SECRET SCAN FAILED:', all_hits) or sys.exit(1))"

tf-check:
	@if command -v terraform >/dev/null 2>&1; then \
		terraform fmt -check -recursive infra/terraform && \
		terraform -chdir=infra/terraform init -backend=false && \
		terraform -chdir=infra/terraform validate; \
	else \
		echo "terraform binary not installed locally; running Python HCL syntax, balance & policy validator..."; \
		printf '%s\n' \
			'import pathlib, re, sys' \
			'tf_dir = pathlib.Path("infra/terraform")' \
			'files = sorted(tf_dir.glob("*.tf"))' \
			'assert len(files) >= 5, f"Expected at least 5 Terraform files in {tf_dir}, found {len(files)}"' \
			'texts = {f.name: f.read_text(encoding="utf-8") for f in files}' \
			'errors = []' \
			'pairs = {"}": "{", "]": "["}' \
			'for fname, src in texts.items():' \
			'    stack, in_str, in_block_comment, i, n = [], False, False, 0, len(src)' \
			'    while i < n:' \
			'        ch = src[i]' \
			'        nxt = src[i + 1] if i + 1 < n else ""' \
			'        if in_block_comment:' \
			'            if ch == "*" and nxt == "/":' \
			'                in_block_comment = False' \
			'                i += 2' \
			'                continue' \
			'            i += 1' \
			'            continue' \
			'        if in_str:' \
			'            if ch == "\\" and i + 1 < n:' \
			'                i += 2' \
			'                continue' \
			'            if ch == "\"":' \
			'                in_str = False' \
			'            i += 1' \
			'            continue' \
			'        if ch == "#" or (ch == "/" and nxt == "/"):' \
			'            nl = src.find("\n", i)' \
			'            i = n if nl == -1 else nl + 1' \
			'            continue' \
			'        if ch == "/" and nxt == "*":' \
			'            in_block_comment = True' \
			'            i += 2' \
			'            continue' \
			'        if ch == "\"":' \
			'            in_str = True' \
			'            i += 1' \
			'            continue' \
			'        if ch in "{[":' \
			'            stack.append(ch)' \
			'        elif ch in "}]":' \
			'            if not stack or stack[-1] != pairs[ch]:' \
			'                errors.append(f"{fname}: unmatched {ch}")' \
			'                break' \
			'            stack.pop()' \
			'        i += 1' \
			'    if in_str:' \
			'        errors.append(f"{fname}: unclosed double-quoted string")' \
			'    if in_block_comment:' \
			'        errors.append(f"{fname}: unclosed block comment")' \
			'    if stack:' \
			'        errors.append(f"{fname}: unclosed delimiters {stack}")' \
			'    if "secret_data" in src or "google_secret_manager_secret_version" in src:' \
			'        errors.append(f"{fname}: forbidden plaintext secret payload/version detected")' \
			'main_tf = texts.get("main.tf", "")' \
			'vars_tf = texts.get("variables.tf", "")' \
			'monitoring_tf = texts.get("monitoring.tf", "")' \
			'for res in ("google_cloud_run_v2_service", "google_sql_database_instance", "google_secret_manager_secret", "google_storage_bucket", "google_sql_user"):' \
			'    if not re.search(rf"resource\s+\"{res}\"\s+\"[^\"]+\"\s*\{{", main_tf):' \
			'        errors.append(f"main.tf: missing required resource block {res}")' \
			'for res in ("google_monitoring_dashboard", "google_monitoring_alert_policy"):' \
			'    if not re.search(rf"resource\s+\"{res}\"\s+\"[^\"]+\"\s*\{{", monitoring_tf):' \
			'        errors.append(f"monitoring.tf: missing required resource block {res}")' \
			'loc_match = re.search(r"env\s*\{\s*name\s*=\s*\"GOOGLE_CLOUD_LOCATION\"\s+value\s*=\s*(\"global\"|var\.vertex_location)\s*\}", main_tf)' \
			'if not loc_match:' \
			'    errors.append("main.tf: GOOGLE_CLOUD_LOCATION must resolve to \"global\" or var.vertex_location")' \
			'elif loc_match.group(1) == "var.vertex_location" and not re.search(r"variable\s+\"vertex_location\"\s*\{[^}]*default\s*=\s*\"global\"", vars_tf, re.DOTALL):' \
			'    errors.append("variables.tf: variable \"vertex_location\" must default to \"global\"")' \
			'if not re.search(r"cpu_idle\s*=\s*false", main_tf):' \
			'    errors.append("main.tf: Cloud Run container resources must set cpu_idle = false")' \
			'if "MESHGUARD_ARTIFACTS_BUCKET" not in main_tf:' \
			'    errors.append("main.tf: Cloud Run env must wire MESHGUARD_ARTIFACTS_BUCKET")' \
			'if errors:' \
			'    print("TF-CHECK FAILED:", errors)' \
			'    sys.exit(1)' \
			'print(f"Verified {len(files)} Terraform HCL modules (balanced delimiters, required GCP + Cloud Monitoring resources, GOOGLE_CLOUD_LOCATION=global, 0 secret_data): " + ", ".join(str(f) for f in files))' \
		| $(PY) -; \
	fi

adk-deploy:
	@echo "=== Google Cloud Agent Starter Pack & ADK Production Deployment ==="
	@echo "1. Bootstrap / align with Agent Starter Pack (optional):"
	@echo "   uvx agent-starter-pack enhance --adk -d cloud_run"
	@echo "2. Deploy containerized ADK runtime to Google Cloud Run:"
	@echo "   adk deploy cloud_run --project \$${GOOGLE_CLOUD_PROJECT:?Set GOOGLE_CLOUD_PROJECT} --region \$${CLOUD_RUN_REGION:-us-central1} --service_name meshguard-npd-agent --with_ui src/meshguard"
	@echo "3. Deploy managed multi-agent hierarchy to Vertex AI Agent Engine:"
	@echo "   adk deploy agent_engine --project \$${GOOGLE_CLOUD_PROJECT:?Set GOOGLE_CLOUD_PROJECT} --region \$${CLOUD_RUN_REGION:-us-central1} --staging_bucket gs://\$${GOOGLE_CLOUD_PROJECT}-meshguard-artifacts-prod src/meshguard"
	@echo "4. Provision governed GCP infrastructure via Terraform:"
	@echo "   terraform -chdir=infra/terraform init && terraform -chdir=infra/terraform apply -var=\"project_id=\$${GOOGLE_CLOUD_PROJECT}\" -var=\"container_image=\$${CONTAINER_IMAGE}\""

deploy-cloud-run:
	bash scripts/deploy_cloud_run.sh

proxy-cloud-run:
	bash scripts/start_cloud_run_proxy.sh
