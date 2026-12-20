// What the Documents page accepts. The server re-checks every one of these rules; this just gives instant feedback.
export const TEXT_MAX_BYTES = 1_000_000;
export const BINARY_MAX_BYTES = 10_000_000;
export const ACCEPT = '.pdf,.docx,.md,.txt';

/** 'text' (read in the browser), 'extract' (PDF / Word: read by the server) or null when not supported. */
export function fileKind(name) {
  const ext = /\.([a-z0-9]+)$/i.exec(name ?? '')?.[1]?.toLowerCase();
  if (ext === 'md' || ext === 'txt') return 'text';
  if (ext === 'pdf' || ext === 'docx') return 'extract';
  return null;
}

export function fileProblem(file) {
  const kind = fileKind(file.name);
  if (!kind) return 'Choose a PDF, Word (.docx), Markdown (.md) or text (.txt) file.';
  if (file.size > (kind === 'text' ? TEXT_MAX_BYTES : BINARY_MAX_BYTES)) {
    return kind === 'text' ? 'Text files must be 1 MB or smaller.' : 'PDF and Word files must be 10 MB or smaller.';
  }
  return '';
}

export const titleFromName = (name) =>
  (name ?? '').replace(/\.[a-z0-9]+$/i, '').replace(/[-_:\s]+/g, ' ').trim().slice(0, 120);
