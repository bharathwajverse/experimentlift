"use client";
export default function ErrorView({ reset }: { reset: () => void }) { return <div className="page-shell"><div role="alert">This workspace could not be displayed. <button onClick={reset}>Try again</button></div></div>; }
