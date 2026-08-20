"use client";

import { useEffect, useState } from "react";
import { Conversation } from "./components/Conversation";

function newSessionId() {
  return `s_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`;
}

export default function Page() {
  // Generated after mount, not during render: this page is prerendered at build
  // time, and a random id would differ between the server HTML and the client,
  // which React reports as a hydration mismatch.
  const [sessionId, setSessionId] = useState<string | null>(null);

  useEffect(() => {
    setSessionId(newSessionId());
  }, []);

  return (
    <main className="flex min-h-full flex-col">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-2 px-4 py-3">
          <div>
            <h1 className="text-sm font-semibold">Northstar Homes — AI Sales Agent</h1>
            <p className="text-xs text-muted">
              Northstar One · Sector 79, Gurugram · 2 &amp; 3 BHK
            </p>
          </div>
          <p className="font-mono text-[10px] text-muted">
            {sessionId ? `session ${sessionId}` : "starting session…"}
          </p>
        </div>
      </header>

      {/* Remounting on a new id gives the hook a clean transcript. */}
      {sessionId ? (
        <Conversation
          key={sessionId}
          sessionId={sessionId}
          onReset={() => setSessionId(newSessionId())}
        />
      ) : null}
    </main>
  );
}
