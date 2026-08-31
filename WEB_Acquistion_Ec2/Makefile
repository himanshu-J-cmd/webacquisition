.PHONY: up down build logs test test-unit shell-api shell-orchestrator lint

# ── Local dev stack ───────────────────────────────────────────────────────────
up:
	cp -n .env.example .env 2>/dev/null || true
	docker compose up --build -d

down:
	docker compose down

build:
	docker compose build

logs:
	docker compose logs -f

restart-%:
	docker compose restart $*

# ── Testing ───────────────────────────────────────────────────────────────────
test: test-shared test-platform-api test-orchestrator test-browser test-egress

test-shared:
	@PYTHONPATH=. python -m pytest shared -v; status=$$?; \
	if [ $$status -eq 5 ]; then echo "No shared tests found"; exit 0; fi; \
	exit $$status

test-platform-api:
	PYTHONPATH=. python -m pytest platform_api/tests -v

test-orchestrator:
	PYTHONPATH=. python -m pytest orchestrator/tests -v

test-browser:
	PYTHONPATH=. python -m pytest browser_service/tests -v

test-egress:
	PYTHONPATH=. python -m pytest egress_proxy/tests -v

# ── Shells ────────────────────────────────────────────────────────────────────
shell-api:
	docker compose exec platform-api bash

shell-orchestrator:
	docker compose exec orchestrator bash

# ── CDK infra ────────────────────────────────────────────────────────────────
cdk-install:
	cd infra && npm install

cdk-synth:
	cd infra && npx cdk synth

cdk-deploy:
	cd infra && npx cdk deploy --all --require-approval never

cdk-destroy:
	cd infra && npx cdk destroy --all --force

# ── Create initial admin API key (after stack is running) ────────────────────
create-admin-key:
	@echo "Bootstrapping admin key via Redis..."
	docker compose exec redis redis-cli hset "apikey:$(ADMIN_API_KEY)" quota 1000000 used 0 is_admin 1
	@echo "Key set: $(ADMIN_API_KEY)"
