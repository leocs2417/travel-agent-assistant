#!/bin/sh
set -eu

# Only copy test inputs. Local .env files, runtime accounts and host dependencies
# stay outside the test working directories.
cp -R /source/backend/app /source/backend/evaluation /source/backend/scripts /source/backend/tests /test/backend/
cp -R /source/frontend/src /source/frontend/public /source/frontend/tests \
  /source/frontend/e2e /source/frontend/e2e-production /test/frontend/
cp /source/frontend/next.config.mjs /source/frontend/postcss.config.mjs \
  /source/frontend/tsconfig.json /source/frontend/vitest.config.ts \
  /source/frontend/playwright.config.ts /source/frontend/playwright.production.config.ts \
  /test/frontend/

backend_tests() { (cd /test/backend && pytest "$@"); }
frontend_tests() { (cd /test/frontend && pnpm test "$@"); }
browser_tests() { (cd /test/frontend && pnpm test:e2e "$@"); }
production_browser_tests() {
  (cd /test/frontend && pnpm build && pnpm test:e2e --config playwright.production.config.ts "$@")
}

suite=${1:-all}
if [ "$#" -gt 0 ]; then shift; fi
case "$suite" in
  backend) backend_tests "$@" ;;
  frontend) frontend_tests "$@" ;;
  browser) browser_tests "$@" ;;
  production-browser) production_browser_tests "$@" ;;
  all) backend_tests && frontend_tests && browser_tests && production_browser_tests ;;
  *) echo "Unknown test suite: $suite" >&2; exit 2 ;;
esac
