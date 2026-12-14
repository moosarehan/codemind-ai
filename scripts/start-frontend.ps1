# Starts the Next.js frontend (dev server) on http://localhost:5173.
# The browser talks only to Next.js; its Backend-for-Frontend forwards /api/* to FastAPI (CODEMIND_API_URL,
# default http://127.0.0.1:8000) with the session taken from an HttpOnly cookie.
# For a production build instead:  npm run build ; npm run start
$Root = Split-Path -Parent $PSScriptRoot
Set-Location "$Root\frontend"
npm run dev
