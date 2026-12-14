// HttpOnly session cookie holding the FastAPI opaque bearer token. Never readable by browser JavaScript.
export const SESSION_COOKIE = "cm_session";
// Header every state-changing browser request must carry (cross-site forms cannot set it without a CORS preflight).
export const CSRF_HEADER = "x-codemind-csrf";
export const SESSION_MAX_AGE_SECONDS = 24 * 60 * 60; // matches the backend SESSION_TTL_HOURS default (24 h)
