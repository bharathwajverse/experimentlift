import type { Metadata } from "next";
import "./styles.css";

export const metadata: Metadata = {
  title: "ExperimentLift · Evidence first",
  description: "A measured workspace for responsible experiments.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>
    <a className="skip-link" href="#main">Skip to content</a>
    <header className="site-header">
      <a className="brand" href="/" aria-label="Experiment Lift home"><span className="brand-mark" aria-hidden="true">E<span>↑</span></span><span>EXPERIMENT<br/>LIFT</span></a>
      <span className="header-note">EVIDENCE BEFORE OPINION <span aria-hidden="true">↗</span></span>
    </header>
    <main id="main">{children}</main>
    <footer className="site-footer"><span>ExperimentLift / Research workspace</span><span>Demo data requires review</span></footer>
  </body></html>;
}
