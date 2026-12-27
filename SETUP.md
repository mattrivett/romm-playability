# Setting up a dedicated RomM user + API token for this tool

Run this once per RomM instance. It gives the automation its own identity — you
can see exactly what it did, revoke it any time, and it can never act with your
admin powers.

## 1. Create the user

RomM admin UI → **Users → Create user**:

- Username: anything (e.g. `bot`, `librarian`, `scraper`)
- Role: **user** (never admin — the tool needs none of that)
- Set a password (the user only ever authenticates via API token; a password is
  required but can be long/random/unused). If your RomM uses OIDC, create the
  user however the provider requires.

## 2. Lock down permissions (Users → edit user)

RomM has two layers and you want least-privilege on BOTH:

**Permission group (dropdown at the top):** pick the most restrictive viewer
group available. The group is the floor — user overrides can *add* to it but
usually can't subtract. If the viewer group grants delete/scan/upload and you
cannot revoke them via overrides, consider creating a custom permission group
with only what's listed below.

**Permission overrides (Advanced permissions) — exact minimum this tool needs:**

| Entity      | READ | WRITE | DELETE |
|-------------|:----:|:-----:|:------:|
| Platforms   |  ✅  |   —   |   —    |
| Games       |  ✅  |  ✅   |   —    |
| Collections |  ✅  |  ✅   |   —    |
| everything else | — |  —  |   —    |

Notes:
- **Games WRITE** is required: collection membership changes (and any
  future metadata tweaks) require rom.edit. It does not imply delete.
- **No DELETE anywhere.** The tool has no delete code path; least-privilege
  means a leaked token can't either.
- Verify the result from the API: `GET /api/permissions/me` should show a small
  grant list (rom.view, rom.edit, collection.view/create/edit, platform.view)
  and `is_admin: false`.

## 3. Create the API token

Settings (user menu) → **API tokens → Create**:

- Name it after the use (e.g. `playability-pipeline`)
- Scopes: enable ONLY `me.read`, `roms.read`, `roms.write`, `platforms.read`,
  `collections.read`, `collections.write`
- Set an **expiration** unless you have a rotation habit; expired tokens fail
  loudly instead of leaking silently.

The token is shown once. Note: token scopes AND the per-secret host binding are
reset whenever you re-create/re-save — re-do both after any rotation.

## 4. Prove the identity before wiring anything

```sh
export ROMM_BASE_URL="https://romm.example.com"
curl -s -H "Authorization: Bearer $TOKEN" "$ROMM_BASE_URL/api/users/me"
# -> expect your bot username, role "user", and the token scopes
curl -s -H "Authorization: Bearer $TOKEN" "$ROMM_BASE_URL/api/permissions/me"
# -> expect is_admin false, small grant list
```

## 5. Make the token available to the pipeline

The pipeline only ever reads `ROMM_API_TOKEN` from the environment — it is
never committed. How you put it there is up to your box:

```sh
# direct (simplest): put these two lines in .env in the repo root (git-ignored;
# chmod 600), then load it with `. ./.env` before running. Or put them in the
# environment of your cron/systemd unit.
export ROMM_BASE_URL="https://romm.example.com"
export ROMM_API_TOKEN="<the token from step 3>"
```

If something else on your box manages secrets (HashiCorp Vault, systemd
`LoadCredential`, a Docker secret, a CI secret store, an assistant platform's
credential vault...), store it there and let that system export it as
`ROMM_API_TOKEN` before the pipeline runs. Whatever the plumbing, prefer
HTTPS for the RomM host so the token never crosses the network in the clear.

## 6. Protect your human collections (config.yaml)

```sh
curl -s -H "Authorization: Bearer $TOKEN" "$ROMM_BASE_URL/api/collections"
```

List any pre-existing collection ids in `safety.existing_collection_ids`.
The apply stage refuses to touch those ids. (If the bot user can't see them at
all — collections are per-user private by default — you get a second natural
layer of protection.)

## 7. Local config

Copy the sample values into `config.local.yaml` (git-ignored):

```yaml
romm:
  base_url: "https://romm.example.com"
safety:
  dry_run: true    # keep true until you have reviewed a dry-run report
```

The token itself never goes in a config file — it is read from the
`ROMM_API_TOKEN` environment variable.
