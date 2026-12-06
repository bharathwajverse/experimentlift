import { defineConfig, devices } from "@playwright/test";
import { resolve } from "node:path";

const issuer = "https://127.0.0.1:8443";
const certificate = resolve("../.oidc-runtime/ca.pem");
const environment = {
  ...process.env,
  EXPERIMENTLIFT_OIDC_ISSUER: issuer,
  EXPERIMENTLIFT_OIDC_CLIENT_ID: "disposable-ci-client",
  EXPERIMENTLIFT_OIDC_CLIENT_SECRET: "disposable-ci-only",
  EXPERIMENTLIFT_APP_ORIGIN: "http://127.0.0.1:3000",
  EXPERIMENTLIFT_API_URL: "http://127.0.0.1:8000",
  AUTH_URL: "http://127.0.0.1:3000",
  // Auth.js v5 beta's React compatibility layer still reads NEXTAUTH_URL.
  NEXTAUTH_URL: "http://127.0.0.1:3000",
  NEXTAUTH_URL_INTERNAL: "http://127.0.0.1:3000",
  NODE_EXTRA_CA_CERTS: certificate,
  SSL_CERT_FILE: certificate,
  M4_TEST_OIDC_ISSUER: issuer,
};

export default defineConfig({
  testDir: "./oidc-e2e", fullyParallel: false, workers: 1, retries: 0,
  use: { ...devices["Desktop Chrome"], baseURL: "http://127.0.0.1:3000",
    // Browser trust exception is limited to the disposable self-signed issuer.
    // Server fetches still verify TLS with the generated certificate above.
    ignoreHTTPSErrors: true, trace: "retain-on-failure" },
  webServer: [
    { command: "python tests/m4_oidc_fixture.py", cwd: "..", env: environment,
      url: `${issuer}/.well-known/openid-configuration`, ignoreHTTPSErrors: true, timeout: 120000 },
    { command: "python tests/m4_web_fixture.py", cwd: "..", env: environment,
      url: "http://127.0.0.1:8000/openapi.json", timeout: 120000 },
    { command: "node node_modules/next/dist/bin/next start -H 127.0.0.1 -p 3000", env: environment,
      url: "http://127.0.0.1:3000", timeout: 120000 },
  ],
});
