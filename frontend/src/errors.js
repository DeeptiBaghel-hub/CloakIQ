const STARTING = 'The server is starting up. Please try again in a moment.';

const FIELD_LABEL = {
  question: 'Question',
  title: 'Title',
  content: 'Document text',
  department: 'Department',
  name: 'Name',
  email: 'Email',
  role: 'Role',
  password: 'Password',
  current_password: 'Current password',
  new_password: 'New password',
};

const humanise = (field) =>
  FIELD_LABEL[field] ?? (String(field).charAt(0).toUpperCase() + String(field).slice(1).replace(/_/g, ' '));

/**
 * Turns an API error body into one readable sentence.
 * FastAPI sends {"detail": "..."} for our own errors and a list of {loc, msg} items for validation errors.
 */
export function messageFrom(body, status) {
  if (typeof body?.detail === 'string') return body.detail;
  if (Array.isArray(body?.detail) && body.detail.length > 0) {
    const first = body.detail[0];
    const field = Array.isArray(first?.loc) ? first.loc.at(-1) : null;
    const reason = typeof first?.msg === 'string' ? first.msg.replace(/\.$/, '') : 'is not valid';
    return field && field !== 'body' ? `${humanise(field)}: ${reason}.` : `${reason}.`;
  }
  return status >= 502 && status <= 504 ? STARTING : `Request failed (${status})`;
}

export { STARTING };
