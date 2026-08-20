"use client";

import { useState } from "react";
import { Conversation } from "./components/Conversation";

function newSessionId() {
  return `s_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`;
}

export default function Page() {
  const [sessionId, setSessionId] = useState(newSessionId);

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
          <p className="font-mono text-[10px] text-muted">session {sessionId}</p>
        </div>
      </header>

      {/* Remounting on a new id gives the hook a clean transcript. */}
      <Conversation
        key={sessionId}
        sessionId={sessionId}
        onReset={() => setSessionId(newSessionId())}
      />
    </main>
  );
}
