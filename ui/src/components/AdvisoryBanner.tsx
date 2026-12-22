import { ShieldCheck } from 'lucide-react';

export function AdvisoryBanner() {
  return (
    <div className="bg-amber-950/60 border-b border-amber-700/50 px-4 py-1.5 text-xs text-amber-200 flex items-center justify-between gap-3">
      <div className="flex items-center gap-2">
        <ShieldCheck className="w-4 h-4 text-amber-400 shrink-0" />
        <span className="font-semibold tracking-wide uppercase text-amber-300">Advisory-Only Boundary</span>
        <span className="text-amber-100/90">
          Human-in-the-loop decision support only. Context Sentinel never auto-freezes accounts, blocks payments, or mutates core banking rails.
        </span>
      </div>
      <span className="hidden md:inline-flex items-center rounded bg-amber-900/60 px-2 py-0.5 font-mono text-[11px] text-amber-300 border border-amber-700/50">
        POINT-IN-TIME · APPEND-ONLY AUDIT
      </span>
    </div>
  );
}
