# Deploying CodeMind AI

Two ways to put CodeMind online:

| | [Quick public demo from your PC](#quick-public-demo-from-your-pc-cloudflare-tunnel) | [Oracle Cloud server](#deploying-on-oracle-cloud-always-free) |
|---|---|---|
| Cost | Free, no account needed | Free (Always Free tier; card needed to sign up) |
| Setup | About 5 minutes | 30–60 minutes |
| Online | Only while your PC is on and the script is running | 24/7 |
| Link | Random, changes on every start: `https://xxxx.trycloudflare.com` | Fixed: `https://<your-ip>.sslip.io` |

---

## Quick public demo from your PC (Cloudflare tunnel)

A free Cloudflare *quick tunnel* gives the CodeMind already running on your PC a public HTTPS link. Cloudflare
describes quick tunnels as meant for testing, with no uptime guarantee: good for a demo at a set time, not for a
site that must always be up.

**One-time setup**

1. Download `cloudflared-windows-amd64.exe` from the official releases page,
   https://github.com/cloudflare/cloudflared/releases, and save it as `tools\cloudflared\cloudflared.exe`.
   (Optional check: Windows shows it as signed by *Cloudflare, Inc.* under *Properties → Digital Signatures*.)
2. Protect registration. Add to the project's `.env` (pick your own code):
   ```
   REGISTRATION_INVITE_CODE=choose-a-code
   ```
3. Mark the login cookie as HTTPS-only. Create `frontend\.env.production.local` containing:
   ```
   CODEMIND_SECURE_COOKIES=true
   ```
4. Build the production frontend:
   ```powershell
   cd frontend; npm run build; cd ..
   ```

**Every time you want it online**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-public.ps1
```

The script starts whatever isn't running yet (Qdrant, API, worker, production frontend), then opens the tunnel.
Look for the line with **`https://....trycloudflare.com`**: that's your public link. Share it together with the
invite code. **Keep the window open**; closing it or pressing **Ctrl+C** takes the site offline.

While the tunnel is open, your PC must stay on and awake (set *Sleep* to *Never* in Windows power settings).

---

## Deploying on Oracle Cloud (Always Free)

This guide puts CodeMind on the internet at an HTTPS address such as `https://129-146-10-20.sslip.io`, on a free
Oracle Cloud server. It takes about 30–60 minutes, most of it waiting for installs.

Everything runs natively on one Ubuntu server, exactly like on your PC: Qdrant, the API, the indexing worker and the
frontend, plus **Caddy** for HTTPS. No Docker is used.

```
 Internet ──HTTPS──▶ Caddy (ports 80/443) ──▶ Next.js frontend (127.0.0.1:5173) ──▶ FastAPI (127.0.0.1:8000)
                                                                                        │        │
                                                                     Qdrant (127.0.0.1:6333)   SQLite (data/)
                                                                                        ▲
                                                                          indexing worker
```

Only Caddy is reachable from the internet. Qdrant, the API and the frontend server listen on `127.0.0.1` only.

---

## What you get for free (as of December 2026)

| Resource | Always Free allowance | CodeMind needs |
|---|---|---|
| Ampere A1 (ARM) compute | **2 OCPUs and 12 GB RAM** in total (reduced from 4 OCPUs/24 GB in June 2026) | 2 OCPUs, 8–12 GB: ✅ |
| Block storage | 200 GB in total, boot volumes included | 50–100 GB: ✅ |

**Three things to know:**

1. **Sign-up needs a credit or debit card** for identity verification. Always Free resources are not charged.
2. **"Out of capacity" errors are common** for Ampere A1 in busy regions. Retry later, or try another availability
   domain. Your *home region* is chosen at sign-up and **cannot be changed**, so pick one close to you.
3. **Oracle may reclaim idle Always Free servers.** An instance counts as idle when, over 7 days, its CPU, network
   *and* memory use all stay below 20%. Oracle emails you before stopping it. A demo that nobody uses for a week is
   at risk; using it now and then keeps it alive.

---

## Step 1 — Create an Oracle Cloud account

1. Go to **https://www.oracle.com/cloud/free/** and click **Start for free**.
2. Fill in your details, choose your **home region** (close to you, and it can't be changed later), and verify
   your card.
3. Wait for the account to be provisioned (usually a few minutes; you'll get an email).

## Step 2 — Create the server

1. In the Oracle Cloud console, open **☰ → Compute → Instances → Create instance**.
2. **Name:** `codemind`.
3. **Image and shape → Edit:**
   - **Image:** *Canonical Ubuntu* **24.04** (not 22.04: CodeMind's code parser needs the newer system libraries).
   - **Shape:** *Ampere* → **VM.Standard.A1.Flex**, with **2 OCPUs** and **12 GB** memory.
4. **Networking:** keep *Create new virtual cloud network* and *Create new public subnet*, and make sure
   **Assign a public IPv4 address** is ticked.
5. **Add SSH keys:** choose **Generate a key pair for me** and click **Save private key**. Keep that file safe:
   it is the only way into the server.
6. **Boot volume:** tick *Specify a custom boot volume size* and enter **100** GB.
7. Click **Create**. When the state turns **Running**, copy the **Public IP address**, for example
   `129.146.10.20`.

> **"Out of capacity for shape VM.Standard.A1.Flex"?** Change the availability domain (AD-2, AD-3) and try again,
> or retry in a few hours. This is Oracle's limit, not a problem with your account.

## Step 3 — Open ports 80 and 443 in Oracle's network firewall

Oracle blocks web traffic by default at the network level (the server's own firewall is handled by the setup script).

1. On the instance page, click the **subnet** link (under *Primary VNIC*).
2. Open the **Security** tab (or **Security Lists**), then the **Default Security List**.
3. **Add Ingress Rules**, twice:

   | Source CIDR | IP protocol | Destination port |
   |---|---|---|
   | `0.0.0.0/0` | TCP | `80` |
   | `0.0.0.0/0` | TCP | `443` |

Port 80 is needed so the free HTTPS certificate can be issued; Caddy then redirects all visitors to HTTPS.

## Step 4 — Connect to the server

In PowerShell on your PC (use the private key file you saved and your server's IP):

```powershell
ssh -i "$HOME\Downloads\ssh-key-2026-12-15.key" ubuntu@129.146.10.20
```

If Windows complains that the key's permissions are too open, run this once and try again:

```powershell
icacls "$HOME\Downloads\ssh-key-2026-12-15.key" /inheritance:r /grant:r "$($env:USERNAME):(R)"
```

Type `yes` when asked to trust the server.

## Step 5 — Install CodeMind

On the server, choose your address. If you don't own a domain, use the free **sslip.io** name, which is just your IP
address with dashes: `129.146.10.20` becomes **`129-146-10-20.sslip.io`**.

```bash
git clone https://github.com/moosarehan/codemind-ai.git
cd codemind-ai
bash deploy/linux/setup.sh 129-146-10-20.sslip.io
```

The script takes 15–40 minutes. It installs everything, builds the frontend, starts the services and requests the
HTTPS certificate. At the end it prints your **registration invite code**: save it.

> Using your own domain instead? Point its DNS **A record** at the server's IP first, then pass the domain name
> (for example `codemind.example.com`) to `setup.sh`.

## Step 6 — Add your NVIDIA API key

The key goes **only** into the server's `.env` file, never into Git:

```bash
nano ~/codemind-ai/.env
```

Find `NVIDIA_API_KEY=`, paste your key after the `=`, save (**Ctrl+O**, **Enter**) and exit (**Ctrl+X**). Then:

```bash
sudo systemctl restart codemind-api codemind-worker
bash ~/codemind-ai/deploy/linux/status.sh
```

All five services should say `active`, and *API ready* should show `"ready":true`.

## Step 7 — Open it

Go to **https://129-146-10-20.sslip.io** (your own address). Click **Get started**, and enter your display name,
email, a password and the **invite code** from step 5. The first account created becomes the administrator.

To try it with the demo repository, upload `data\demo\taskvault.zip` from **your PC** under **Repositories →
Import repository → ZIP upload**. Public GitHub URLs work too.

---

## Who can sign up?

Registration is protected by the invite code in `.env`, so strangers can't create accounts and use up your NVIDIA
limits. Share the code only with people who should have access.

| Setting in `.env` | Effect |
|---|---|
| `REGISTRATION_INVITE_CODE=abc123` | Sign-up requires this code (the setup script generates a random one) |
| `REGISTRATION_INVITE_CODE=` (empty) | Anyone can sign up |
| `REGISTRATION_ENABLED=false` | Nobody can sign up; existing users can still sign in |

After changing `.env`, run `sudo systemctl restart codemind-api`.

## Everyday commands (on the server)

| Task | Command |
|---|---|
| Check everything | `bash ~/codemind-ai/deploy/linux/status.sh` |
| Update to the latest code from GitHub | `bash ~/codemind-ai/deploy/linux/update.sh` |
| Restart everything | `sudo systemctl restart codemind-qdrant codemind-api codemind-worker codemind-frontend` |
| API logs | `journalctl -u codemind-api -n 100 --no-pager` |
| Indexing worker logs | `journalctl -u codemind-worker -f` |
| HTTPS / certificate logs | `journalctl -u caddy -n 50 --no-pager` |

The services start automatically when the server reboots.

## Backups

All data lives in `~/codemind-ai/data/` (SQLite databases, Qdrant storage and imported repositories) plus
`~/codemind-ai/.env`. To copy a backup to your PC, stop the services briefly so the databases are consistent:

```bash
sudo systemctl stop codemind-worker codemind-api codemind-qdrant
tar -czf ~/codemind-backup.tar.gz -C ~/codemind-ai data .env
sudo systemctl start codemind-qdrant codemind-api codemind-worker
```

```powershell
scp -i "$HOME\Downloads\ssh-key-2026-12-15.key" ubuntu@129.146.10.20:codemind-backup.tar.gz .
```

The backup contains your secrets (`.env`): keep it private.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Browser can't connect at all | Step 3 (ingress rules for ports 80 and 443) is missing, or the IP in the address is wrong. |
| "Your connection is not private" or no certificate | Caddy couldn't get a certificate: check `journalctl -u caddy`. Port 80 must be open, and a custom domain's DNS must point at the server. |
| "The CodeMind API is not reachable" | `journalctl -u codemind-api -n 100`. Usually a mistake in `.env`. |
| Answers fail with authentication errors | `NVIDIA_API_KEY` is missing or wrong in `.env`; fix it and restart the API and worker. |
| Imports stay at "queued" | The worker isn't running: `journalctl -u codemind-worker -n 100`. |
| `setup.sh` says glibc is too old | The server runs Ubuntu 22.04. Recreate it with **Ubuntu 24.04**. |
| "A valid invite code is required" | Use the code printed by `setup.sh`, or read it with `grep INVITE ~/codemind-ai/.env`. |

## Security checklist

- ✅ Only ports 22 (SSH), 80 and 443 are open; Qdrant, the API and Next.js listen on `127.0.0.1`.
- ✅ HTTPS everywhere, with an automatic certificate; the session cookie is `Secure`, `HttpOnly` and `SameSite=Strict`.
- ✅ `.env` is readable only by its owner (`chmod 600`) and is never committed.
- ✅ Registration requires an invite code.
- ✅ Services run as your normal user, not as root.
- Keep the SSH private key safe, and apply Ubuntu updates now and then: `sudo apt update && sudo apt upgrade`.

## Verification status

The setup script was checked for shell syntax, and every Python dependency was confirmed to have Linux wheels for
both ARM64 (Oracle Ampere) and x86_64, including CPU-only PyTorch. **It has not yet been run end-to-end on a real
Linux server**: the development PC cannot run Linux virtual machines. The first deployment is that test; if a step
fails, `journalctl` shows why.
