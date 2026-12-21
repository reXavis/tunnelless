# Deployment on the compute PC

```
 browser ──HTTPS──► router :80/:443 ──► compute PC: Caddy (TLS Let's Encrypt) ──► 127.0.0.1:8080 tunnelless gui
 https://<domain>      (port forwarding)          security headers                login + signed cookie
                                                                                  tunnelless worker ──► Ansys
```

The GUI only listens on `127.0.0.1`; the only exposed piece is Caddy.

## First setup (once)

1. **No CGNAT**: the router WAN IP must match the one shown by https://ifconfig.me. If it
   does not, or it is in `100.64.0.0/10`, `10.x`, `172.16-31.x` or `192.168.x`, ask the ISP
   for a public IP.
2. **Fixed LAN IP** for the PC (DHCP reservation on the router).
3. **Port forwarding**: TCP 80 and 443 (and UDP 443, HTTP/3) to that IP. Port 80 is used by
   Let's Encrypt to validate and Caddy redirects it to HTTPS.
4. **Dynamic DNS**: the router DDNS or DuckDNS. Check with `nslookup <domain>`.
5. **Users**: `tunnelless user add <name>` (min. 10 characters). Also `user list` and
   `user del <name>`.
6. **Services** (PowerShell as administrator, in the repo root):

   ```powershell
   winget install NSSM.NSSM
   winget install CaddyServer.Caddy
   powershell -ExecutionPolicy Bypass -File scripts\install_services.ps1 -Domain <domain> -Email <email>
   ```

   Creates `tunnelless-worker`, `tunnelless-gui` and `tunnelless-caddy` (they start when the PC
   boots and restart if they crash), opens 80/443 only for Caddy and writes to `logs/`. GUI
   and worker run with your Windows account (Fluent needs your profile and the license): the
   script asks for its password in a window. Remove everything: `-Remove`.
7. **GitHub credentials for the service account**: Settings commits and pushes the YAML
   files, and the GUI service cannot open a GitHub login window. Logged in with the same
   Windows account as the services, run one `git push` by hand (a real change or
   `git push origin main` with nothing new) and complete the login if asked; Git Credential
   Manager stores the token for that account. Without it the change is saved and committed
   locally, the GUI reports that the push failed and the next `git pull` merges it.

If SpaceClaim did not work in batch from a service (not verified, see [status.md](status.md)):
remove the worker service and launch `scripts\worker.bat` with a scheduled task "at log on";
GUI and Caddy stay as services.

## Runs from before the English version

Runs computed before the project moved to English (Dec 2026, e.g. the E_V1 reference)
keep their Spanish output names (`post/calidad_malla/histograma.*`, cameras `abajo`,
`izquierda`, `arriba`, `detras`, `delante`, scene `E5_oq_mala`). The GUI pairs them with
the current names (`mesh_quality`, `bottom`, `left`, `top`, `rear`, `front`, `E5_low_oq`)
when comparing side by side. The old GUI addresses `/nuevo` and `/ajustes` redirect to
`/new` and `/settings`.

## Updating

In an administrator console, in the repo root, with no running runs.

Caddy depends on the GUI (`DependOnService`), so Windows refuses to stop or restart
`tunnelless-gui` while `tunnelless-caddy` runs: always stop Caddy first and start it last.
The web is down for that minute.

1. `git pull`. Changes made in Settings are already in the repo (the GUI commits and pushes
   when saving), so they do not clash.
2. Only Python code changes (stopping the worker aborts the running run and marks it as
   failed):

   ```powershell
   nssm stop tunnelless-caddy
   nssm restart tunnelless-gui
   nssm restart tunnelless-worker
   nssm start tunnelless-caddy
   ```

3. Dependencies or `pyproject.toml` change: stop all three first (on Windows `pip` cannot
   replace `tunnelless.exe` while in use):

   ```powershell
   nssm stop tunnelless-caddy
   nssm stop tunnelless-gui
   nssm stop tunnelless-worker
   .venv\Scripts\pip install -e .
   nssm start tunnelless-worker
   nssm start tunnelless-gui
   nssm start tunnelless-caddy
   ```

## Security

- Everything is behind the login: pages, STL, images, downloads and websocket. Without a
  session `/api/*` answers 401 and the pages lead to `/login` (HTML without JS). Only the
  logos (`/assets/`) and `/prefs` (sets the language/theme cookie) are public.
- Passwords PBKDF2-SHA256 (600 000 iterations, own salt) in `config/users.json`. Changing
  the password or deleting the user closes their sessions; deleting `config/secret.key` and
  restarting the GUI closes all of them. Neither goes to git.
- Signed session cookie, `HttpOnly`, `Secure`, `SameSite=Lax`, 14 days.
- Brute force: 8 consecutive failures lock the user for 5 min; 20 failures in 15 min lock the
  IP (it comes from Caddy in `X-Forwarded-For`, accepted only from 127.0.0.1). Failures are
  logged in `logs/tunnelless-gui.log`.
- Websocket only from the same origin.
- Caddy (`deploy/Caddyfile`): HSTS, `nosniff`, no iframes, `Referrer-Policy`, no `Server`
  header, max. upload 1 GB, access log in `logs/caddy-access.log`.

The download ("Download" on a run) is an uncompressed zip generated on the fly, without
temporary files: it starts at once even if the `.dat` weighs GB.
