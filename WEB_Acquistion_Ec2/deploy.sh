#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
#  deploy.sh  —  Automated AWS deployment for Web Acquisition Platform
#
#  Usage:
#    ./deploy.sh --profile PROFILE [--env dev|prod] [--dry-run] [--destroy]
#                [--skip-npm] [--help]
#
#  Required config (in .env.deploy or exported in shell):
#    ADMIN_API_KEY
#
#  Optional:
#    ANTHROPIC_API_KEY, OPENAI_API_KEY
#
#  First-time quickstart:
#    cp .env.deploy.example .env.deploy   # edit values
#    chmod +x deploy.sh
#    ./deploy.sh --profile scraper-dev --env dev
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INFRA_DIR="$SCRIPT_DIR/infra"
OUTPUTS_FILE="$SCRIPT_DIR/cdk-outputs.json"
LOG_FILE="$SCRIPT_DIR/deploy.log"

# ── ANSI colours ──────────────────────────────────────────────────────────────
R='\033[0;31m'; G='\033[0;32m'; Y='\033[1;33m'
B='\033[0;34m'; C='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

# ── Defaults ──────────────────────────────────────────────────────────────────
DEPLOY_ENV="dev"
AWS_PROFILE_ARG=""
DRY_RUN=false
DESTROY=false
SKIP_NPM=false

# ── Logging (tee to file + stdout) ───────────────────────────────────────────
exec > >(tee -a "$LOG_FILE") 2>&1

ts()   { date -u +%H:%M:%SZ; }
info() { echo -e "$(ts) ${C}[INFO]${NC}  $*"; }
ok()   { echo -e "$(ts) ${G}[ OK ]${NC}  $*"; }
warn() { echo -e "$(ts) ${Y}[WARN]${NC}  $*"; }
die()  { echo -e "$(ts) ${R}[FAIL]${NC}  $*" >&2; exit 1; }
step() { echo -e "\n$(ts) ${BOLD}${B}═══ $* ═══${NC}"; }

# ── Usage ─────────────────────────────────────────────────────────────────────
usage() {
  cat <<'USAGE'
deploy.sh — Web Acquisition Platform  ·  AWS Deployment Script

Usage:
  ./deploy.sh --profile PROFILE [OPTIONS]

Options:
  --env ENV           Target environment: dev or prod  (default: dev)
  --profile PROFILE   AWS CLI/CDK profile name          (required)
  --dry-run           Synthesise CloudFormation templates but do not deploy
  --destroy           Tear down all stacks (prompts before deleting)
  --skip-npm          Skip npm ci in infra/ (node_modules already present)
  --help              Show this help

Configuration (in .env.deploy or exported before running):
  ADMIN_API_KEY       Initial platform admin API key            (required)
  ANTHROPIC_API_KEY   Anthropic API key                        (optional)
  OPENAI_API_KEY      OpenAI API key                           (optional)

Architecture deployed:
  Networking → ElastiCache → Data (S3/DynamoDB/KMS) → ECS Cluster
  → Egress Proxy → Browser Service → Orchestrator → Platform API (+ ALB)

First-time setup:
  cp .env.deploy.example .env.deploy
  # Edit .env.deploy with real values
  ./deploy.sh --profile scraper-dev --env dev

Teardown:
  ./deploy.sh --profile scraper-dev --env dev --destroy
USAGE
}

# ── Argument parsing ──────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --env)
      [[ -n "${2:-}" ]] || die "--env requires a value: dev or prod"
      DEPLOY_ENV="$2"; shift 2 ;;
    --profile)
      [[ -n "${2:-}" ]] || die "--profile requires a profile name"
      AWS_PROFILE_ARG="$2"; shift 2 ;;
    --dry-run)        DRY_RUN=true;    shift ;;
    --destroy)        DESTROY=true;    shift ;;
    --skip-npm)       SKIP_NPM=true;   shift ;;
    --help|-h)        usage; exit 0 ;;
    *) die "Unknown option: $1  (run --help for usage)" ;;
  esac
done

[[ "$DEPLOY_ENV" =~ ^(dev|prod)$ ]] \
  || die "Invalid --env '$DEPLOY_ENV'. Must be 'dev' or 'prod'."

STACK_PREFIX="ScrapingPlatform-${DEPLOY_ENV}"

# ── Load .env.deploy ──────────────────────────────────────────────────────────
ENV_FILE="$SCRIPT_DIR/.env.deploy"
if [[ -f "$ENV_FILE" ]]; then
  info "Loading $ENV_FILE"
  set -o allexport
  # shellcheck source=/dev/null
  source "$ENV_FILE"
  set +o allexport
fi

API_KEYS_SECRET_NAME="web-acquisition-platform-${DEPLOY_ENV}-api-keys"

# ── Pre-flight checks ─────────────────────────────────────────────────────────
step "Pre-flight checks"

need_cmd() {
  local cmd="$1" hint="$2"
  command -v "$cmd" &>/dev/null \
    || die "'$cmd' not found.  $hint"
  ok "$cmd  ($(command -v "$cmd"))"
}

need_cmd aws     "Install AWS CLI v2: https://docs.aws.amazon.com/cli/latest/userguide/install-cliv2.html"
need_cmd node    "Install Node.js ≥18: https://nodejs.org"
need_cmd npm     "Included with Node.js ≥18"
need_cmd npx     "Included with Node.js ≥18"
need_cmd docker  "Install Docker Desktop: https://docs.docker.com/get-docker/"
need_cmd python3 "Install Python 3.9+: https://python.org"

NODE_MAJ=$(node --version | tr -dc '0-9.' | cut -d. -f1)
(( NODE_MAJ >= 18 )) \
  || die "Node.js ≥18 required (found $(node --version)).  Install from https://nodejs.org"
ok "Node.js $(node --version)"

docker info &>/dev/null \
  || die "Docker daemon is not running. Start Docker Desktop and retry."
ok "Docker daemon is running"

HAS_JQ=false
if command -v jq &>/dev/null; then
  HAS_JQ=true
  ok "jq $(jq --version)"
else
  warn "jq not installed — stack output parsing limited.  Install: brew install jq / apt install jq"
fi

# ── Validate required config ──────────────────────────────────────────────────
step "Validating configuration"

need_var() {
  [[ -n "${!1:-}" ]] \
    || die "Required variable '$1' is not set.  Add it to .env.deploy or export it."
}

need_var ADMIN_API_KEY
[[ -n "$AWS_PROFILE_ARG" ]] \
  || die "Required argument '--profile PROFILE' is missing."

[[ ${#ADMIN_API_KEY} -ge 16 ]] \
  || die "ADMIN_API_KEY must be at least 16 characters (got ${#ADMIN_API_KEY})."

[[ -n "${ANTHROPIC_API_KEY:-}" ]] \
  || warn "ANTHROPIC_API_KEY not set — Anthropic enrichment will be unavailable"
[[ -n "${OPENAI_API_KEY:-}" ]] \
  || warn "OPENAI_API_KEY not set — OpenAI enrichment will be unavailable"

info "Environment  : $DEPLOY_ENV"
info "Profile      : $AWS_PROFILE_ARG"
info "Stack prefix : $STACK_PREFIX"
info "API key secret: $API_KEYS_SECRET_NAME"
ok "Configuration valid"

# ── AWS credential check ──────────────────────────────────────────────────────
step "Verifying AWS credentials"

AWS_PROFILE_ARGS=(--profile "$AWS_PROFILE_ARG")
CDK_PROFILE_ARGS=(--profile "$AWS_PROFILE_ARG")
# Ignore ambient AWS_PROFILE and pass the selected profile explicitly.
export -n AWS_PROFILE 2>/dev/null || true

CALLER_JSON=$(aws sts get-caller-identity "${AWS_PROFILE_ARGS[@]}" --output json 2>&1) \
  || die "AWS credentials not configured or invalid for profile '$AWS_PROFILE_ARG'.  Run 'aws configure --profile $AWS_PROFILE_ARG'."

if $HAS_JQ; then
  ACTUAL_ACCT=$(echo "$CALLER_JSON" | jq -r '.Account')
  CALLER_ARN=$(echo  "$CALLER_JSON" | jq -r '.Arn')
else
  ACTUAL_ACCT=$(aws sts get-caller-identity "${AWS_PROFILE_ARGS[@]}" --query Account --output text)
  CALLER_ARN=$(aws  sts get-caller-identity "${AWS_PROFILE_ARGS[@]}" --query Arn     --output text)
fi

ok "Authenticated as $CALLER_ARN"
info "Credential account: $ACTUAL_ACCT"

# ── Destroy mode ──────────────────────────────────────────────────────────────
if $DESTROY; then
  step "Destroy all stacks  (env=$DEPLOY_ENV)"
  warn "This permanently deletes all $DEPLOY_ENV infrastructure."
  if [[ "$DEPLOY_ENV" == "prod" ]]; then
    warn "S3 buckets and DynamoDB tables use retainData=true and will NOT be deleted."
    warn "Remove them manually via the AWS Console if required."
  fi
  echo ""
  echo -en "${Y}  Type 'destroy $DEPLOY_ENV' to confirm: ${NC}"
  read -r CONFIRM
  [[ "$CONFIRM" == "destroy $DEPLOY_ENV" ]] || { info "Aborted — nothing deleted."; exit 0; }

  (cd "$INFRA_DIR" && npx cdk destroy --all --force -c "env=$DEPLOY_ENV" "${CDK_PROFILE_ARGS[@]}")
  ok "All stacks for '$DEPLOY_ENV' destroyed"
  exit 0
fi

# ── npm dependencies ──────────────────────────────────────────────────────────
if ! $SKIP_NPM; then
  step "Installing CDK npm dependencies"
  if (cd "$INFRA_DIR" && npm ci --prefer-offline --silent 2>/dev/null); then
    ok "npm ci (offline cache)"
  else
    info "Offline install failed — running npm install"
    (cd "$INFRA_DIR" && npm install --silent)
    ok "npm install"
  fi
fi

# ── CDK Synth ─────────────────────────────────────────────────────────────────
step "Synthesising CloudFormation templates"
(cd "$INFRA_DIR" && npx cdk synth -c "env=$DEPLOY_ENV" --quiet "${CDK_PROFILE_ARGS[@]}")
ok "Synthesis successful — templates written to infra/cdk.out/"

if $DRY_RUN; then
  info "--dry-run: stopping before deployment.  Inspect infra/cdk.out/ for generated templates."
  exit 0
fi

# ── CDK Deploy ────────────────────────────────────────────────────────────────
step "Deploying stacks to AWS  [env=$DEPLOY_ENV]"
info "First deploy: ~25–35 min (ElastiCache provision + Docker image builds)."
info "Subsequent deploys (code changes only): ~5–10 min."

(cd "$INFRA_DIR" && npx cdk deploy \
  --all \
  -c "env=$DEPLOY_ENV" \
  --require-approval never \
  --outputs-file "$OUTPUTS_FILE" \
  "${CDK_PROFILE_ARGS[@]}")

ok "All stacks deployed"

# ── Extract stack outputs ─────────────────────────────────────────────────────
step "Reading stack outputs"

ALB_URL=""; L1_BUCKET=""; L2_BUCKET=""; REDIS_ENDPOINT=""

if [[ -f "$OUTPUTS_FILE" ]] && $HAS_JQ; then
  _out() {
    jq -r ".\"$1\" | to_entries[]? | select(.key | contains(\"$2\")) | .value" \
      "$OUTPUTS_FILE" 2>/dev/null | head -1 || true
  }
  ALB_URL=$(       _out "${STACK_PREFIX}-PlatformApi"   "PlatformApiUrl")
  L1_BUCKET=$(     _out "${STACK_PREFIX}-Data"          "L1BucketName")
  L2_BUCKET=$(     _out "${STACK_PREFIX}-Data"          "L2BucketName")
  REDIS_ENDPOINT=$(  _out "${STACK_PREFIX}-ElastiCache"  "RedisEndpoint")

  [[ -n "$ALB_URL" ]]        && info "Platform API URL  : $ALB_URL"
  [[ -n "$L1_BUCKET" ]]      && info "L1 Cache Bucket   : $L1_BUCKET"
  [[ -n "$L2_BUCKET" ]]      && info "L2 Cache Bucket   : $L2_BUCKET"
  [[ -n "$REDIS_ENDPOINT" ]] && info "Redis Endpoint    : $REDIS_ENDPOINT"
else
  warn "Stack output parsing unavailable (jq required and $OUTPUTS_FILE must exist)"
fi

# ── Populate Secrets Manager ──────────────────────────────────────────────────
step "Populating AWS Secrets Manager  (secret: $API_KEYS_SECRET_NAME)"

SECRET_JSON=$(python3 - \
    "$ADMIN_API_KEY" \
    "${ANTHROPIC_API_KEY:-}" \
    "${OPENAI_API_KEY:-}" \
  <<'PYEOF'
import json, sys
d = {"admin_api_key": sys.argv[1]}
if sys.argv[2]: d["anthropic_api_key"] = sys.argv[2]
if sys.argv[3]: d["openai_api_key"]    = sys.argv[3]
print(json.dumps(d))
PYEOF
)

VERSION_ID=$(aws secretsmanager put-secret-value \
  "${AWS_PROFILE_ARGS[@]}" \
  --secret-id "$API_KEYS_SECRET_NAME" \
  --secret-string "$SECRET_JSON" \
  --query VersionId \
  --output text)

ok "Secret updated  (version: $VERSION_ID)"

# ── Force-redeploy Platform API to pick up the fresh secret ──────────────────
step "Triggering Platform API redeployment  (loads secrets on startup)"

CLUSTER_ARN=$(aws ecs list-clusters \
  "${AWS_PROFILE_ARGS[@]}" \
  --query "clusterArns[?contains(@, '${STACK_PREFIX}-Cluster')]" \
  --output text 2>/dev/null | awk '{print $1}' || true)

if [[ -z "$CLUSTER_ARN" ]]; then
  warn "ECS cluster '${STACK_PREFIX}-Cluster' not found — skipping force-redeploy"
else
  ok "ECS cluster: $CLUSTER_ARN"

  PLATFORM_SVC=$(aws ecs list-services \
    "${AWS_PROFILE_ARGS[@]}" \
    --cluster "$CLUSTER_ARN" \
    --query   "serviceArns[?contains(@, 'latform')]" \
    --output  text 2>/dev/null | awk '{print $1}' || true)

  if [[ -n "$PLATFORM_SVC" ]]; then
    aws ecs update-service \
      "${AWS_PROFILE_ARGS[@]}" \
      --cluster "$CLUSTER_ARN" \
      --service "$PLATFORM_SVC" \
      --force-new-deployment \
      --output  text \
      --query   "service.status" \
      | xargs -I{} info "Platform API redeployment triggered  (status: {})"
    ok "New platform-api task will read secret and seed the admin key"
  else
    warn "platform-api service not found — admin key will be seeded on next natural restart"
  fi
fi

# ── Wait for ECS services to stabilise ───────────────────────────────────────
step "Waiting for ECS services to stabilise  (timeout: 10 min)"

if [[ -n "${CLUSTER_ARN:-}" ]]; then
  # Collect all service ARNs (AWS CLI paginates; head -20 is a safety cap)
  SERVICES=$(aws ecs list-services \
    "${AWS_PROFILE_ARGS[@]}" \
    --cluster "$CLUSTER_ARN" \
    --query   "serviceArns" \
    --output  text 2>/dev/null | tr '\t' ' ' || true)

  if [[ -n "$SERVICES" ]]; then
    info "Waiting on: $(echo "$SERVICES" | tr ' ' '\n' | sed 's|.*/||' | tr '\n' ' ')"
    # shellcheck disable=SC2086
    aws ecs wait services-stable \
      "${AWS_PROFILE_ARGS[@]}" \
      --cluster  "$CLUSTER_ARN" \
      --services $SERVICES \
    && ok "All ECS services stable" \
    || warn "ECS wait timed out — services may still be starting. Check CloudWatch Logs."
  else
    warn "No services found in cluster"
  fi
else
  warn "Cluster ARN unavailable — skipping ECS wait"
fi

# ── Health check ──────────────────────────────────────────────────────────────
step "Running API health check"

if [[ -n "$ALB_URL" ]]; then
  # Strip trailing slash
  ALB_URL="${ALB_URL%/}"
  info "Polling $ALB_URL/health  (30 attempts × 10 s = 5 min max)"

  HEALTH_OK=false
  for i in $(seq 1 30); do
    HTTP=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 \
           "$ALB_URL/health" 2>/dev/null || echo "000")
    if [[ "$HTTP" == "200" ]]; then
      HEALTH_OK=true
      break
    fi
    info "  attempt $i/30 — HTTP $HTTP — retrying in 10 s..."
    sleep 10
  done

  $HEALTH_OK \
    && ok "Health check passed  (HTTP 200)" \
    || warn "Health check did not pass — the service may still be warming up.  Retry: curl $ALB_URL/health"
else
  warn "ALB URL not available — skipping HTTP health check"
  warn "Find the URL in the CloudFormation console under ${STACK_PREFIX}-PlatformApi outputs."
fi

# ── Deployment summary ────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}${G}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${BOLD}${G}║   Deployment complete  ·  env=$DEPLOY_ENV$(printf '%*s' $((28 - ${#DEPLOY_ENV})) '')║${NC}"
echo -e "${BOLD}${G}╚══════════════════════════════════════════════════════════════╝${NC}"
echo ""
[[ -n "$ALB_URL" ]]      && printf "  %-18s %s\n" "Platform API URL"  "$ALB_URL"
printf "  %-18s %s\n"   "Admin API key"     "$ADMIN_API_KEY"
printf "  %-18s %s\n"   "Account"           "$ACTUAL_ACCT"
printf "  %-18s %s\n"   "AWS profile"       "$AWS_PROFILE_ARG"
printf "  %-18s %s\n"   "Deploy log"        "$LOG_FILE"
printf "  %-18s %s\n"   "Stack outputs"     "$OUTPUTS_FILE"
echo ""
echo -e "  ${BOLD}Verify the deployment:${NC}"
if [[ -n "$ALB_URL" ]]; then
  echo "    curl -s -H 'X-API-Key: $ADMIN_API_KEY' $ALB_URL/health"
fi
echo ""
echo -e "  ${BOLD}Create a user API key:${NC}"
if [[ -n "$ALB_URL" ]]; then
  echo "    curl -s -X POST \\"
  echo "         -H 'X-API-Key: $ADMIN_API_KEY' \\"
  echo "         -H 'Content-Type: application/json' \\"
  echo "         -d '{\"quota\": 5000}' \\"
  echo "         $ALB_URL/admin/keys"
fi
echo ""
echo -e "  ${BOLD}Stream service logs:${NC}"
echo "    aws logs tail /scraper/platform-api --profile $AWS_PROFILE_ARG --follow"
echo ""
echo -e "  ${BOLD}Update a single service (e.g. after code change):${NC}"
echo "    ./deploy.sh --profile $AWS_PROFILE_ARG --env $DEPLOY_ENV"
echo ""
echo -e "  ${BOLD}Teardown:${NC}"
echo "    ./deploy.sh --profile $AWS_PROFILE_ARG --env $DEPLOY_ENV --destroy"
echo ""
