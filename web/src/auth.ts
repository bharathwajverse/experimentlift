import NextAuth from "next-auth";

const issuer = process.env.EXPERIMENTLIFT_OIDC_ISSUER;
const clientId = process.env.EXPERIMENTLIFT_OIDC_CLIENT_ID;
const clientSecret = process.env.EXPERIMENTLIFT_OIDC_CLIENT_SECRET;

export const { handlers, auth, signIn, signOut } = NextAuth({
  providers: issuer && clientId && clientSecret &&
    new TextEncoder().encode(process.env.AUTH_SECRET ?? "").byteLength >= 32 ? [{
    id: "experimentlift",
    name: "Workspace identity",
    type: "oidc",
    issuer,
    clientId,
    clientSecret,
    checks: ["pkce", "state"],
  }] : [],
  session: { strategy: "jwt", maxAge: 60 * 60 },
  callbacks: {
    async jwt({ token, account }) {
      if (account) {
        token.backendAccessToken = account.access_token;
        token.backendExpiresAt = account.expires_at;
      }
      return token;
    },
    async session({ session }) {
      // Auth.js publishes this object at /api/auth/session. Never include the
      // backend access token or provider account details here.
      return { user: { name: session.user?.name ?? null,
                       email: session.user?.email ?? null,
                       image: null }, expires: session.expires };
    },
  },
});
