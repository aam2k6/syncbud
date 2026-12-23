# M1 deploy steps (for Akul)

Everything below needs **your** accounts, so Claude prepared it but ran none of it. It costs
nothing: OCI Always Free, DuckDNS, GHCR, Let's Encrypt and Vercel Hobby are all free. Budget
about 60–90 minutes the first time. Commands run in WSL2 Ubuntu from `~/dev/syncbud` unless a
step says otherwise.

**ADR-006 is accepted (option A).** The kernels pod needs its AppArmor profile loaded; the
OpenTofu default `kernels_apparmor = "complain"` does that, and the end of step 4 switches it to enforce.

## 1. Tools (one time)

```bash
# OpenTofu (MPL-2.0) — official installer, standalone binary into ~/.local/bin, no sudo:
mkdir -p ~/.local/bin && cd /tmp
curl -fsSLO https://github.com/opentofu/opentofu/releases/download/v1.13.12/tofu_1.13.12_linux_amd64.tar.gz
echo "febcebe26ebe2929634b30af516666aa37ca41a96d327c05282180e3f135eaa7  tofu_1.13.12_linux_amd64.tar.gz" | sha256sum -c
tar xzf tofu_1.13.12_linux_amd64.tar.gz tofu && mv tofu ~/.local/bin/ && cd ~/dev/syncbud
tofu version
```

## 2. OCI account and API key

1. Sign up at <https://signup.cloud.oracle.com/> (Always Free; a card is asked for identity
   only). Pick a **home region** with A1 capacity (Frankfurt, Ashburn and Phoenix are often
   full; if `tofu apply` later says "Out of host capacity", retry later or pick another AD).
2. Console → profile icon → **My profile** → **API keys** → **Add API key** → *Generate API
   key pair* → download the private key → **Add**. Copy the "Configuration file preview".
3. Save it:
   ```bash
   mkdir -p ~/.oci && chmod 700 ~/.oci
   mv ~/Downloads/*.pem ~/.oci/oci_api_key.pem   # or wherever WSL sees the download
   chmod 600 ~/.oci/oci_api_key.pem
   nano ~/.oci/config   # paste the preview; set key_file=~/.oci/oci_api_key.pem
   chmod 600 ~/.oci/config
   ```
4. Note your **tenancy OCID** (it is in the preview; the root compartment uses it).

## 3. SSH key for the VM and for GitHub Actions

```bash
ssh-keygen -t ed25519 -f ~/.ssh/syncbud_deploy -C syncbud-deploy -N ""
cat ~/.ssh/syncbud_deploy.pub
```

## 4. Create the VM (`tofu apply`)

```bash
cd infra/tofu
cp terraform.tfvars.example terraform.tfvars
nano terraform.tfvars
#   region           = "<your home region>"
#   compartment_ocid = "<tenancy OCID>"
#   ssh_public_key   = "<contents of ~/.ssh/syncbud_deploy.pub>"
#   kernels_apparmor = "complain"   # the default (ADR-006 option A, accepted); later "enforce"
tofu init
tofu plan -out m1.tfplan      # read it: 1 VCN, IGW, route table, security list, subnet,
                              # 1 instance, 1 volume + attachment, 1 bucket
tofu apply m1.tfplan
tofu output                   # public_ip, ssh, backup_bucket
```

Keep `infra/tofu/terraform.tfstate` safe (it is git-ignored); copy it to a private place.

Wait ~5 minutes for cloud-init, then check:

```bash
ssh -i ~/.ssh/syncbud_deploy ubuntu@<public_ip> 'cloud-init status --wait; kubectl --kubeconfig /etc/rancher/k3s/k3s.yaml get nodes; df -h /data'
ssh -i ~/.ssh/syncbud_deploy ubuntu@<public_ip> 'sudo aa-status | grep syncbud || echo "AppArmor profile not loaded"'
ssh-keyscan -t ed25519 <public_ip> > /tmp/syncbud_known_hosts   # for the GitHub secret below
```

ADR-006, option A: with `complain`, run the deploy (step 7), then on the VM
`sudo journalctl -k | grep -i apparmor | grep syncbud` — no `DENIED`/`ALLOWED` lines for real
work means you can switch: `sudo apparmor_parser -r /etc/apparmor.d/syncbud-kernels` (enforce)
and set `kernels_apparmor = "enforce"` in `terraform.tfvars` for future rebuilds.

## 5. DuckDNS (free hostname)

1. <https://www.duckdns.org> → sign in → add a subdomain, e.g. `syncbud-akul` → set its IP to
   the `public_ip` output. Copy the **token** shown at the top.
2. Your API domain is `syncbud-akul.duckdns.org` (used below as `SYNCBUD_DOMAIN`).

## 6. GitHub secrets and variables

Repository → Settings → **Environments** → New environment `production` (optionally require
your approval). Then Settings → Secrets and variables → Actions:

| Kind | Name | Value |
|---|---|---|
| Secret | `DEPLOY_HOST` | the VM `public_ip` |
| Secret | `DEPLOY_SSH_KEY` | contents of `~/.ssh/syncbud_deploy` (private key) |
| Secret | `DEPLOY_KNOWN_HOSTS` | contents of `/tmp/syncbud_known_hosts` |
| Secret | `POSTGRES_PASSWORD` | `openssl rand -base64 32` |
| Secret | `GUEST_TOKEN_SECRET` | `openssl rand -base64 48` |
| Secret | `DUCKDNS_TOKEN` | the DuckDNS token |
| Secret (optional) | `GHCR_PULL_TOKEN` | only if the GHCR packages stay private: a classic PAT with `read:packages` |
| Secret (optional) | `GROQ_API_KEY` | free Groq key for better aim compilation (step 6a); leave unset for local only |
| Secret (optional) | `CLOUDFLARE_API_KEY` | free Workers AI token, the second hosted tier (step 6b) |
| Secret (optional) | `CLOUDFLARE_ACCOUNT_ID` | your Cloudflare account id (step 6b); needed with the token |
| Variable (optional) | `SYNCBUD_LLM_HOSTED` | provider list; leave unset for the default in ADR-002 |
| Variable | `SYNCBUD_DOMAIN` | `syncbud-akul.duckdns.org` |
| Variable | `SYNCBUD_WEB_ORIGINS` | your Vercel URL, e.g. `https://syncbud.vercel.app` |
| Variable (optional) | `ACME_EMAIL` | email for Let's Encrypt expiry notices |

GHCR: after the first deploy pushes images, either set each package
(`syncbud-api`, `syncbud-worker`, `syncbud-kernels`) to **Public** under your GitHub profile →
Packages → Package settings, or add `GHCR_PULL_TOKEN`.

### 6a. Optional: free hosted tier for aim compilation (ADR-002)

The local 3–4B model compiles usable maps but misses the quality target (≥ 90% of essential
concepts on the golden aims; see ADR-002). With a free Groq key the compile worker tries Groq
first and falls back to the local model on any error or at 80% of the free limits. Each
compiled map is cached, so an aim is compiled once.

1. Sign up at https://console.groq.com (free plan, no card) and create an API key.
   In Groq console → Settings → Data Controls, enable Zero Data Retention.
2. Locally: put `GROQ_API_KEY=...` in `.env` (never commit it), then run `make eval-hosted`.
   It compiles the golden aims through Groq and writes `evals/reports/eval-hosted.json`
   (look at `mean_recall`). Send me the report, or the numbers, for ADR-002.
3. Production: add the GitHub secret `GROQ_API_KEY`. The deploy creates the `llm-hosted`
   Kubernetes secret; without it the compile is local only.

Privacy (ADR-008): Groq receives the aim text and Wikipedia passages. Uploaded notes stay with
the local model unless a learner turns on "Use my uploaded notes with the online AI for better
results" (off by default). Groq does not retain inference data by default
(https://console.groq.com/docs/your-data); ZDR also turns off its abuse-monitoring logs.
Free limits per model are small (10 requests/minute, 100/day, 8K tokens/minute at the time of
writing), so expect about 2–3 compiled aims per model per day before the local fallback.

### 6b. Optional: second free hosted tier, Cloudflare Workers AI (ADR-002)

Used after Groq's free limits run out, before the local model. Cloudflare does not train on
Workers AI inputs and does not retain them for standard requests. Its free allocation is
10,000 neurons a day (about 1–2 compiled aims).

1. Sign up at https://dash.cloudflare.com (the free Workers plan needs no card).
2. Copy your **Account ID**: dashboard → Workers & Pages (or any domain's overview) → right
   sidebar, "Account ID".
3. Create a token: My Profile → API Tokens → Create Token → "Workers AI" template (permission
   *Workers AI: Read* and *Edit* on your account) → Create. Copy it once.
4. Locally: put `CLOUDFLARE_API_KEY=...` and `CLOUDFLARE_ACCOUNT_ID=...` in `.env`, then run
   `make eval-hosted` (it uses Groq first if that key is also set; to test Cloudflare alone,
   leave `GROQ_API_KEY` empty for that run).
5. Production: add the GitHub secrets `CLOUDFLARE_API_KEY` and `CLOUDFLARE_ACCOUNT_ID`.

Do not upgrade to Workers Paid: on the free plan, requests past the daily allocation fail
and SyncBud falls back to the local model, so it can never cost money.

## 7. Deploy the backend

Actions → **deploy** → Run workflow (branch `main` after the M1 PR is merged). It builds
amd64 + arm64 images, pushes them, applies `infra/k8s/overlays/prod`, runs migrations, waits
for every rollout and runs `infra/smoke.sh https://$SYNCBUD_DOMAIN`. The first run also pulls
the model (about 2.5 GB), so allow ~20 minutes.

If a rollout waits forever: `ssh ... 'kubectl --kubeconfig /etc/rancher/k3s/k3s.yaml -n syncbud get pods; ... describe pod <name>'`.
The usual causes: kernels pod blocked (AppArmor profile not loaded, step 4), image pull denied
(step 6, GHCR), certificate pending (DuckDNS IP wrong, or port 80 blocked).

## 8. Frontend on Vercel (Hobby, free)

1. <https://vercel.com/new> → import `aam2k6/syncbud` → **Root directory** `apps/web` →
   framework Next.js (detected). Build command `pnpm --filter @syncbud/web build` with install
   command `corepack enable && pnpm install --frozen-lockfile` (root `pnpm-lock.yaml`).
2. Environment variables: `NEXT_PUBLIC_API_URL=https://<SYNCBUD_DOMAIN>`,
   `NEXT_TELEMETRY_DISABLED=1`.
3. Deploy, then make sure the Vercel URL equals `SYNCBUD_WEB_ORIGINS` (CORS). If it differs,
   update the variable and re-run the deploy workflow.

## 9. Live acceptance check (M1)

On the Vercel URL: finish onboarding with an aim (e.g. "How binary search works") → watch the
progress (CPU-only compile takes several minutes, see ADR-007) → open the map → start the
suggested concept → answer Transfer items until it shows **Understood**. That completes M1's
live acceptance ("a learner completes Transfer items on the live deployment").

## Rebuild from scratch (SRS 13.3, target under 60 minutes)

`tofu destroy` then steps 4, 6 (only `DEPLOY_HOST`/`DEPLOY_KNOWN_HOSTS` change), 5 (new IP) and
7. Data in Postgres is lost unless restored from the backup bucket (backups arrive in M8).
