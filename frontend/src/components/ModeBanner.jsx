import { useEffect, useState } from 'react';
import { getLlmMode } from '../api.js';

/** Says plainly when answers come from the scripted stand-in model instead of a real LLM. */
export default function ModeBanner() {
  const [mode, setMode] = useState(null);
  useEffect(() => {
    let live = true;
    getLlmMode().then((m) => live && setMode(m));
    return () => { live = false; };
  }, []);
  if (mode !== 'demo') return null;
  return (
    <p className="mode-banner" role="note">
      <strong>Demo mode.</strong> Answers here come from a scripted stand-in model, so the AI costs nothing to run.
      The permission checks, search and audit log are the real thing; run the project with an OpenAI key for
      real-model answers.
    </p>
  );
}
