# TaskVault

TaskVault is a small personal file vault. Users register, log in, upload files and manage them;
administrators manage user roles.

## Stack

- **Backend:** FastAPI on Python 3.11+, SQLite via the standard library `sqlite3` module
- **Frontend:** React + TypeScript (Vite)
- **Auth:** signed bearer access tokens, PBKDF2 password hashing, role-based access control

## Running locally

```bash
cd backend
pip install -r requirements.txt
export TASKVAULT_SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
uvicorn app.main:create_app --factory --reload
```

```bash
cd frontend
npm install
npm run dev
```

## Tests

```bash
cd backend && pytest
```

See `docs/ARCHITECTURE.md` and `docs/API.md` for details.
