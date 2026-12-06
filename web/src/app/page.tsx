import { auth } from "@/auth";
import { WorkspaceEntry } from "@/components/workspace-entry";

export const dynamic = "force-dynamic";

export default async function Home() {
  const configured = Boolean(process.env.EXPERIMENTLIFT_OIDC_ISSUER &&
    process.env.EXPERIMENTLIFT_OIDC_CLIENT_ID && process.env.EXPERIMENTLIFT_OIDC_CLIENT_SECRET &&
    new TextEncoder().encode(process.env.AUTH_SECRET ?? "").byteLength >= 32 &&
    process.env.EXPERIMENTLIFT_API_URL);
  const session = configured ? await auth() : null;
  return <div className="home">
    <section className="hero" aria-labelledby="hero-title">
      <p className="eyebrow">01 / DECISION STUDIO</p>
      <h1 id="hero-title">Better experiments.<br/><em>Clearer evidence.</em></h1>
      <p className="hero-copy">Set a question, prepare a measured rollout, and keep every decision tied to its evidence.</p>
      <div className="hero-rule"><span>DESIGN</span><span>MEASURE</span><span>DECIDE</span></div>
    </section>
    <section className="entry-panel" aria-labelledby="entry-title">
      <p className="eyebrow">WORKSPACE ACCESS</p>
      <h2 id="entry-title">Your work starts here.</h2>
      {!configured ? <div className="notice" role="status">Identity provider and API settings are required before this workspace can open.</div>
        : session ? <WorkspaceEntry />
        : <><p>Sign in with your workspace identity to continue.</p><a className="button" href="/api/auth/signin">Sign in</a></>}
      <p className="fine-print">Only workspace members can view experiments. Changes require owner permission.</p>
    </section>
  </div>;
}
