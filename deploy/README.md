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
git clone <your-repo-url> mhews

# on your computer (use the folder name from step 1)
scp -r deploy/backups/2026-12-18_022321 user@server:~/mhews/deploy/backups/
```

## 3. Start it on the server

The server needs Docker (with Compose).

```bash
cd ~/mhews
./deploy/deploy.sh          # first time: creates deploy/.env, then stops
nano deploy/.env            # change the two lines below, save
./deploy/deploy.sh          # starts the database, loads the backup, starts the website
```

The two lines to change in `deploy/.env` (use your server's name or IP address):

```
ALLOWED_HOSTS=203.0.113.10
CSRF_TRUSTED_ORIGINS=http://203.0.113.10
```

Open `http://<server>/admin/` and log in with the same admin account as on your computer.

## 4. Create an API token for the harvester

```bash
./deploy/deploy.sh manage drf_create_token api
```

Use this token in `sprout_to_mhews.py` with `-u http://<server>`.

## Updating after code changes

```bash
cd ~/mhews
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
