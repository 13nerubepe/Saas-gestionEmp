#!/usr/bin/env bash
# Deploy main to the server. Run FROM YOUR PC (Git Bash), at the repository root:
#   deploy/deploy.sh 13.37.42.1            (deploys main)
#   deploy/deploy.sh 13.37.42.1 my-branch  (deploys another pushed branch)
#
# 1. Builds the Angular app locally (the 1 GB server cannot build it).
# 2. Updates the code on the server to origin/<branch> (main by default).
# 3. Uploads the Angular build, then rebuilds and restarts the containers.
# 4. Checks that the site answers and runs the deployed commit, both for the
#    API (/api/v1/health/) and for the Angular app (/version.json).
#
# It refuses to run if your local branch is not exactly origin/<branch>: the
# Angular app is built from your working copy, the API from GitHub, and both
# must come from the same commit.
set -euo pipefail

HOST="${1:?Usage: deploy/deploy.sh <server-ip> [branch]}"
BRANCH="${2:-main}"
KEY="${SSH_KEY:-$HOME/.ssh/saas-gestionemp-key.pem}"
SSH_BIN=ssh
# On Windows, Git Bash's ssh rejects keys stored on NTFS ("bad permissions"):
# use Windows' own OpenSSH, which honours the icacls restriction, with a Windows path.
if [ -x /c/Windows/System32/OpenSSH/ssh.exe ]; then
    SSH_BIN=/c/Windows/System32/OpenSSH/ssh.exe
    KEY="$(cygpath -w "$KEY")"
fi
SSH=("$SSH_BIN" -i "$KEY" -o StrictHostKeyChecking=accept-new "ubuntu@$HOST")
APP_DIR="saas-gestionemp"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [ "$(git -C "$ROOT" branch --show-current)" != "$BRANCH" ]; then
    echo "Check out $BRANCH locally first: the Angular app is built from your working copy." >&2
    exit 1
fi
if [ -n "$(git -C "$ROOT" status --porcelain -- web-erpemployes)" ]; then
    echo "web-erpemployes has uncommitted changes: commit them, or the server would get code that is not on main." >&2
    exit 1
fi
git -C "$ROOT" fetch --quiet origin "$BRANCH"
LOCAL="$(git -C "$ROOT" rev-parse HEAD)"
REMOTE="$(git -C "$ROOT" rev-parse "origin/$BRANCH")"
if [ "$LOCAL" != "$REMOTE" ]; then
    echo "Your $BRANCH (${LOCAL:0:7}) is not origin/$BRANCH (${REMOTE:0:7}) on GitHub." >&2
    echo "Run 'git pull origin $BRANCH' (push your own commits first, through a pull request for main)." >&2
    exit 1
fi
COMMIT="${LOCAL:0:7}"
echo "==> Deploying $BRANCH at $COMMIT: $(git -C "$ROOT" log -1 --format=%s)"

echo "==> Building the Angular app (production)"
(cd "$ROOT/web-erpemployes" && npm ci --no-audit --no-fund && npx ng build --configuration production)
DIST="$ROOT/web-erpemployes/dist/sakai-ng/browser"
printf '{"commit":"%s"}\n' "$COMMIT" > "$DIST/version.json"

echo "==> Updating the code on the server"
# The exact commit checked above, even if someone pushed in the meantime.
"${SSH[@]}" "cd $APP_DIR && git fetch --quiet origin && git checkout --quiet -B $BRANCH $LOCAL"
"${SSH[@]}" "test -f $APP_DIR/deploy/.env" || { echo "deploy/.env is missing on the server (see deploy/README.md)." >&2; exit 1; }

echo "==> Uploading the Angular build"
tar -czf - -C "$DIST" . |
    "${SSH[@]}" "rm -rf $APP_DIR/deploy/frontend.new && mkdir -p $APP_DIR/deploy/frontend.new && tar -xzf - -C $APP_DIR/deploy/frontend.new && rm -rf $APP_DIR/deploy/frontend.old && (mv $APP_DIR/deploy/frontend $APP_DIR/deploy/frontend.old 2>/dev/null || true) && mv $APP_DIR/deploy/frontend.new $APP_DIR/deploy/frontend"

echo "==> Rebuilding and restarting the containers"
# Caddy keeps the replaced frontend folder open until it restarts: restart it,
# or it goes on serving the previous Angular build.
"${SSH[@]}" "cd $APP_DIR/deploy && APP_COMMIT=$COMMIT docker compose -f docker-compose.prod.yml up -d --build --remove-orphans && docker compose -f docker-compose.prod.yml restart caddy && docker image prune -f >/dev/null"

SITE="$("${SSH[@]}" "grep -E '^APP_DOMAIN=' $APP_DIR/deploy/.env | cut -d= -f2-" | tr -d '\r')"
echo "==> Checking https://$SITE"
EXPECTED="\"commit\":\"$COMMIT\""
for _ in $(seq 1 30); do
    API="$(curl -fsS "https://$SITE/api/v1/health/" 2>/dev/null || true)"
    WEB="$(curl -fsS "https://$SITE/version.json" 2>/dev/null || true)"
    if [[ "$API" == *"$EXPECTED"* && "$WEB" == *"$EXPECTED"* ]]; then
        echo "OK: https://$SITE is up and runs $COMMIT (API and Angular app)."
        exit 0
    fi
    sleep 5
done
echo "The site does not answer with $COMMIT yet (check https://$SITE/api/v1/health/ and /version.json). Logs: ssh to the server, then: cd $APP_DIR/deploy && docker compose -f docker-compose.prod.yml logs --tail 100" >&2
exit 1
