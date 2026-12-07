// Runtime validation: disclose key names, never configuration values.
function origin(key) {
  let url;
  try { url = new URL(process.env[key] ?? ""); } catch { throw new Error(`Invalid ${key}`); }
  const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if ((url.protocol !== "https:" && !(url.protocol === "http:" && loopback)) ||
      url.username || url.password || url.hash || url.search || url.pathname !== "/") {
    throw new Error(`Invalid ${key}`);
  }
  return url.origin;
}

try {
  const app = origin("EXPERIMENTLIFT_APP_ORIGIN");
  for (const key of ["AUTH_URL", "NEXTAUTH_URL", "NEXTAUTH_URL_INTERNAL"]) {
    if (origin(key) !== app) throw new Error(`Mismatched ${key}`);
  }
  origin("EXPERIMENTLIFT_API_URL");
  const issuer = new URL(process.env.EXPERIMENTLIFT_OIDC_ISSUER ?? "");
  if (issuer.protocol !== "https:" || issuer.username || issuer.password || issuer.hash) {
    throw new Error("Invalid EXPERIMENTLIFT_OIDC_ISSUER");
  }
  for (const key of ["EXPERIMENTLIFT_OIDC_CLIENT_ID", "EXPERIMENTLIFT_OIDC_CLIENT_SECRET"]) {
    if (!process.env[key]?.trim()) throw new Error(`Missing ${key}`);
  }
  if (Buffer.byteLength(process.env.AUTH_SECRET ?? "") < 32) throw new Error("Invalid AUTH_SECRET");
} catch {
  // URL constructors can include the input in errors: keep the public error fixed.
  process.stderr.write("Invalid web deployment configuration; check the documented environment keys.\n");
  process.exit(1);
}
if (!process.argv.includes("--check-only")) await import("./server.js");
