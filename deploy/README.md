# Deploying the MHEWS impact database

## What is not in git

| File | What to do |
|---|---|
| `deploy/backups/<date>/` (database + screenshots) | Copy to the server by hand (step 2) |
| `deploy/.env` (passwords and settings) | Nothing to copy: created on the server in step 3 |

## 1. On your computer: make a backup

```bash
cd impact_database
./deploy/backup.sh
```

This creates a folder like `deploy/backups/2026-12-18_022321/`.

## 2. Copy the code and the backup to the server

```bash
# on the server
git clone https://github.com/<your-account>/mhews_database.git

# on your computer (use the folder name from step 1)
scp -r deploy/backups/2026-12-18_022321 user@server:~/mhews_database/deploy/backups/
```

## 3. Start it on the server

The server needs Docker (with Compose).

```bash
cd ~/mhews_database
./deploy/deploy.sh          # first time: creates deploy/.env, then stops
./deploy/deploy.sh          # starts the database, loads the backup, starts the website
```

`deploy/.env` is already set up for `opmthredds.gem.spc.int`, the path `/mhews` and port
`8087`. Only edit it if one of those is different. Check the port is free first:
`ss -ltn | grep 8087` should print nothing.

## 4. Add it to the server's nginx

Paste the contents of `deploy/nginx/server-snippet.conf` inside the `server { ... }` block of
`/etc/nginx/conf.d/apache.conf` (before the final `}`), then:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

Open https://opmthredds.gem.spc.int/mhews/admin/ and log in with the same admin account as
on your computer. The API is at https://opmthredds.gem.spc.int/mhews/api/

## 5. Create an API token for the harvester

```bash
./deploy/deploy.sh manage drf_create_token api
```

Use this token in `sprout_to_mhews.py` with `-u https://opmthredds.gem.spc.int/mhews`.

## Updating after code changes

```bash
cd ~/mhews_database
git pull
./deploy/deploy.sh
```

Your data on the server is kept.

## Useful commands

```bash
./deploy/deploy.sh status                  # are the containers running?
./deploy/deploy.sh logs web                # see errors
./deploy/deploy.sh backup                  # back up the server's data
./deploy/deploy.sh restore                 # load the newest backup (replaces server data, asks first)
./deploy/deploy.sh manage changepassword admin
./deploy/deploy.sh down                    # stop (data is kept)
```
