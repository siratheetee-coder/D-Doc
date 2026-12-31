# Deploy by merging a pull request

Once this is set up, you never need to SSH in to update the live site.

1. Each fix arrives as a **pull request** with a plain summary and the exact changes.
2. You read it in the GitHub app (or github.com) on your phone.
3. Wait for the **Tests** check on the pull request to turn green, then tap **Merge**.
   GitHub runs the full test suite once more, then logs into the VPS, pulls `main` into `/opt/ddoc`,
   installs Python packages if `requirements.txt` changed, restarts `ddoc` and checks
   that `/healthz` answers. You can watch it in the **Actions** tab.

Nothing reaches the live site until you merge **and** the tests pass. If the new version
does not start, the workflow puts the previous version back by itself and marks the run
failed; the Actions log says what happened. Going back changes the code only, never the
schools' data.
To run a deploy again without a new merge: Actions > Deploy to VPS > Run workflow.

The workflow is [.github/workflows/deploy.yml](../.github/workflows/deploy.yml).

---

## One-time setup (about 10 minutes, needs your computer once)

**Never send the private key, a password or any secret in a chat or email,
including to Claude.** It only goes into GitHub's Secrets page.

### Step 1: run the setup script on the VPS

SSH into the VPS the usual way, then run:

```bash
cd /opt/ddoc
sudo -u ddoc git fetch origin auto-deploy-vps
sudo -u ddoc git show origin/auto-deploy-vps:deploy/setup-github-deploy.sh > /tmp/setup-github-deploy.sh
sudo bash /tmp/setup-github-deploy.sh
```

(The fetch only downloads the script. It does not change the running site.
After this pull request is merged, the script is also at `deploy/setup-github-deploy.sh`.)

The script:
- creates a `deploy` user that can only run `git` and `pip` as `ddoc` and
  `systemctl restart ddoc`, nothing else;
- makes a new SSH key just for GitHub (no terminal, no port forwarding);
- prints the values for Step 2, then deletes the private key from the server.

Keep the terminal open for Step 2.

### Step 2: add the repository secrets

Open github.com/siratheetee-coder/D-Doc > **Settings** > **Secrets and variables** >
**Actions** > **New repository secret**, and add:

| Name | Value |
|---|---|
| `VPS_HOST` | your server's IP address or domain |
| `VPS_USER` | `deploy` |
| `VPS_SSH_KEY` | the private key the script printed, from `-----BEGIN` to `-----END ...-----` |
| `VPS_HOST_KEY` | the one line the script printed (starts with `ssh-ed25519`) |
| `VPS_PORT` | only if SSH is not on port 22 |
| `VPS_APP_DIR` | only if the app is not in `/opt/ddoc` |

Then close the terminal or clear it, so the key isn't left on screen.

### Step 3: merge the pull request

Merging is the first deploy. Check the **Actions** tab for a green check.
If it's red, open the run to see which step failed.

---

## Good to know

- If `deploy/ddoc.service` changes, the workflow prints a note: install the new unit
  by hand as in [LAUNCH_RUNBOOK.md](LAUNCH_RUNBOOK.md) section 2. It doesn't do this itself,
  because that needs full root rights.
- To stop automatic deploys: delete the `VPS_SSH_KEY` secret, or on the VPS remove
  the `github-actions-deploy@d-doc` line from `/home/deploy/.ssh/authorized_keys`.
- To make a new key: run the setup script again and replace `VPS_SSH_KEY`.
