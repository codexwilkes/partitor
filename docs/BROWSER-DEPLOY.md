<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# Deploy the browser build (maintainer)

This file is for the maintainer. It describes how `deploy-browser.sh` uploads `dist/` to Cloudflare
Pages. Users do not need it. Build and test locally: `platforms/browser/README.md`.

## Test site on Cloudflare Pages

For a live test by the maintainer, at <https://test.partitor.ca/> (project `partitor-test`). The site is the
same static `dist/`: Cloudflare only sends the files, and the engine still runs in the browser. Put the site
behind Cloudflare Access **before** the first upload, so that only you can open it. The public site
(`partitor-app`, <https://app.partitor.ca/>) is open: see "Public project".

`deploy-browser.sh` needs Node 22.12 or later (Wrangler 4). When the `node` on `PATH` is older, it uses the oldest
Node of nvm that is new enough (`NVM_DIR`, default `~/.nvm`) and says so; the dry run checks this too. It also needs these
settings, in the environment or in `.local/browser-deploy.env` (git-ignored, mode 0600):

```
CLOUDFLARE_API_TOKEN=...      # an API token with the permission Account > Cloudflare Pages > Edit
CLOUDFLARE_ACCOUNT_ID=...
CF_BROWSER_PROJECT=partitor-test
```

The script reads the file and does not run it, and it never prints the values. It refuses a working
tree with local changes (`--allow-dirty` overrides), so that `SOURCE.txt` names the commit that runs.
`--ref TAG` builds an annotated tag in a temporary git worktree instead (the working tree is not
used, and the worktree is removed after). `--dry-run` checks the settings and shows the commands
only. Wrangler comes from the lock file `deploy/package-lock.json`
(Wrangler and every package below it, with their hashes): at the first deploy the script runs `npm ci`
once into `~/.cache/partitor-deploy/wrangler-<hash of the lock>` (`PARTITOR_DEPLOY_CACHE` moves it) and
checks the version. `WRANGLER` (the path of a Wrangler program) overrides it. To update Wrangler: change
the version in `deploy/package.json` and in the script, run `npm install --package-lock-only` in
`deploy/`, put the `spdx` line back at the top of the lock file (npm drops it), and read the change of the
lock file before you commit it.

One-time set-up:

1. Make the Pages project (Direct Upload), from a folder outside the repository:
   `~/.cache/partitor-deploy/wrangler-*/node_modules/.bin/wrangler pages project create partitor-test --production-branch main --force`
   (after one `--dry-run`-free deploy, or `npm ci` in a copy of `deploy/`).
   Wrangler 4.166 tries to make a new project as a Workers project, and that fails for a folder
   without `package.json`; `--force` makes a Pages project, as for the website. Give `--force` only
   here: later commands find the Pages project. If the name is taken on `pages.dev`, Cloudflare
   adds a suffix to the address; Wrangler shows it.
2. Optional: a custom domain (the test site uses `test.partitor.ca`). Add it before Access covers
   it: Cloudflare cannot add a domain that an Access policy already covers. In the project:
   Custom domains > Set up a custom domain. If the dashboard does not add the DNS record, add it
   in the zone: CNAME, name `test`, target `<project>.pages.dev`, proxied. Choose the final address
   early: the browser keeps the library per address, so a new address starts with an empty library.
3. Turn on Access for the previews: in the project, Settings > General > Preview access >
   Restrict previews. This makes a self-hosted Access application "<project> - Cloudflare Pages"
   with the hostname `*.<project>.pages.dev` and a policy "Cloudflare Pages Preview URLs". Access
   needs a Zero Trust plan on the account; the Free plan is enough. Each upload gets its own
   address `<hash>.<project>.pages.dev`, and this hostname covers it.
4. Cover the other addresses in the same application: Zero Trust > Access controls >
   Applications > the application > Edit > Add public hostname. Add `<project>.pages.dev` (empty
   subdomain) and the custom domain (subdomain `test`, domain `partitor.ca`). Without these, the
   production address and the custom domain are public. Check the policy: Cloudflare fills its
   Include rule with the e-mail addresses of the account members; keep only the people who may
   test. Check from any computer: `curl -sI https://<address>/` must give 302 to
   `<team>.cloudflareaccess.com`, for each address.
5. Push the commit to GitHub, so that the link in `SOURCE.txt` works.

Each upload:

```
platforms/browser/deploy-browser.sh --dry-run
platforms/browser/deploy-browser.sh
```

Check: open each address (`<project>.pages.dev`, and the custom domain) in a private window.
Access must ask for a log-in. After the log-in,
the site root must say "Ready" (and `/dev`: "Ready"), not that it needs the COOP and COEP headers. The
first visit downloads about 58 MiB. If the Access session ends while the page is open, the next
file the page loads fails: reload the page and log in again. The library is in the storage of this
address in this browser: another browser, or a new address, starts empty.

## Public project

Two Pages projects (plan B5): `partitor-test` takes any commit, behind Access; the public project
takes only a tag that passed CI. Its name is `partitor-app`, or `CF_BROWSER_PUBLIC` in the environment or
the env file. It serves <https://app.partitor.ca/>, open to everyone, without Cloudflare Access
(maintainer's decision, 2026-12-04).

One-time set-up: make the project as in step 1 above (`... pages project create partitor-app
--production-branch main --force`), deploy a tag (below), then add the custom domain `app`.
Access works by hostname, not by project: no Access application may name `app.partitor.ca` or
`partitor-app.pages.dev`. Check: `curl -sI https://app.partitor.ca/` must give 200. For that project the script needs `--ref TAG`, and `gh` must find a
CI run of the tag's commit whose required jobs all passed (a "best effort" job, macOS, is not required). It
needs no GitHub release. Without `--ref`, or without a
passed run, it stops before the build. A tag goes to both projects at the same time
(`docs/RELEASING.md`, "Browser build").

```
platforms/browser/deploy-browser.sh --ref 0.23.0                     # test project, a tag
CF_BROWSER_PROJECT=partitor-app platforms/browser/deploy-browser.sh --ref 0.23.0  # public
```

Lock down, if a problem shows: Zero Trust > Access controls > Applications > the `partitor-test`
application > add the public hostnames `app.partitor.ca` and `partitor-app.pages.dev` > Save. Its
policy (the maintainer only) applies at once. To take the site off instead: Pages > `partitor-app` >
Custom domains > remove `app.partitor.ca`.

Roll back: Cloudflare Pages > the project > Deployments > an older deployment > Rollback. The site
shows its version (`build.json` and `SOURCE.txt` name the commit, AGPL section 13; the page footer links `SOURCE.txt`).
