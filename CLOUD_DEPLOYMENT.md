# CineMatch — Cloud & Docker Deployment Documentation

This document covers the complete **containerization, Linux server provisioning, deployment steps, verification results, and live-demo commands** for the CineMatch Hybrid Movie Recommender System. It is structured so the team can directly include it in the final PDF report and prepare for individual viva questions.

---

## 1. Deployment Architecture Overview

CineMatch is deployed as a **four-service containerized web application** managed by **Docker Compose** on an **Ubuntu 24.04 LTS Server** virtual machine.

```mermaid
flowchart LR
    Browser["Web Browser\nhttp://192.168.56.10/"] -->|HTTP :80| UFW["Ubuntu UFW Firewall\n(Allow 22/tcp, 80/tcp)"]
    UFW --> Web["web container\nNginx 1.27 + React SPA"]
    Web -->|"/api/* reverse proxy"| Backend["backend container\nFastAPI + Uvicorn :8000"]
    Backend -->|SQLAlchemy + psycopg| DB["db container\nPostgreSQL 16"]
    Trainer["trainer container\n(one-shot job)"] -->|writes models & eval| VolModel[("Docker Volume:\ncinematch_modeldata")]
    Backend -->|reads model.joblib| VolModel
    DB -->|persists tables| VolPG[("Docker Volume:\ncinematch_pgdata")]
```

### Containerized Services (`docker-compose.yml`)

| Service | Base Image / Build | Role | Startup & Restart Policy | Health / Completion Check |
|---|---|---|---|---|
| **`db`** | `postgres:16-alpine` | Persistent relational database for users, movies, and ratings | `restart: unless-stopped` | `pg_isready` every 5s |
| **`trainer`** | `./backend` (`python:3.13-slim`) | One-shot job (`python -m recsys.train`) that trains/evaluates the 5 recommender models and stores artifacts in `/data` | `restart: "no"`, waits for `db` healthy | Exits with code `0` (skips if artifacts already exist) |
| **`backend`** | `./backend` (`python:3.13-slim`) | FastAPI REST API + hybrid recommender engine served by Uvicorn on port `8000` (internal network only) | `restart: unless-stopped`, waits for `db` healthy & `trainer` exit `0` | HTTP GET `http://localhost:8000/api/health` every 15s |
| **`web`** | `./frontend` (`node:22-alpine` → `nginx:1.27-alpine`) | Serves the compiled React SPA and reverse-proxies `/api/` to `backend:8000` on host port `80` | `restart: unless-stopped`, waits for `backend` healthy | HTTP GET `http://127.0.0.1/` every 30s |

### Persistent Storage & Networking

- **Docker Network (`cinematch_default`):** Internal bridge network created by Docker Compose. Services communicate securely by service name (`db`, `backend`), and **only `web` exposes port `80`** to the host.
- **Named Volume `cinematch_pgdata`:** Mounted at `/var/lib/postgresql/data` inside `db` so user accounts, added movies, and ratings survive container restarts.
- **Named Volume `cinematch_modeldata`:** Mounted at `/data` inside both `trainer` and `backend` to share raw datasets (`/data/raw`) and trained model artifacts (`/data/artifacts`).

---

## 2. Containerization Files Summary

All Docker and web-server configuration files are stored in the project repository:

1. **`docker-compose.yml`** — Defines the four services (`db`, `trainer`, `backend`, `web`), environment variable injection from `.env`, dependency ordering via `depends_on` conditions (`service_healthy`, `service_completed_successfully`), restart policies, port mapping (`${WEB_PORT:-80}:80`), and named volumes.
2. **`backend/Dockerfile`** — Uses `python:3.13-slim`, installs pinned dependencies from `requirements.txt`, copies `recsys/` and `app/`, creates a non-root user (`cinematch`, UID `1000`) owning `/data`, defines a `HEALTHCHECK` against `/api/health`, and starts `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1`.
3. **`frontend/Dockerfile`** — Uses a **multi-stage build**:
   - **Stage 1 (`node:22-alpine`):** Runs `npm ci` and `npm run build` to compile the Vite/React production bundle (`dist/`).
   - **Stage 2 (`nginx:1.27-alpine`):** Copies only `nginx.conf` and the static `dist/` build output, keeping the final runtime image minimal and secure. Includes a `HEALTHCHECK` targeting `http://127.0.0.1/`.
   - *Fix applied during deployment:* Updated the `HEALTHCHECK` URL from `http://localhost/` to `http://127.0.0.1/` because Alpine's BusyBox `wget` resolves `localhost` to IPv6 (`::1`) first while Nginx listens on IPv4 (`listen 80;`).
4. **`frontend/nginx.conf`** — Configures Nginx on port `80` with:
   - Gzip compression for CSS, JS, JSON, and SVG.
   - Reverse proxy for `/api/` forwarding requests and client IP headers to `http://backend:8000`.
   - 1-year immutable browser caching for hashed `/assets/`, and `no-cache` + `try_files $uri /index.html` to support client-side React Router paths.
5. **`.env.example` / `.env`** — Stores runtime secrets (`POSTGRES_PASSWORD`, `JWT_SECRET`), seeded account credentials (`ADMIN_USERNAME`, `ADMIN_PASSWORD`, `DEMO_USERNAME`, `DEMO_PASSWORD`), and `WEB_PORT`.

---

## 3. Linux Server Provisioning (Ubuntu 24.04 LTS VM)

To deploy the containerized stack on a real Linux server that remains reliably accessible even without internet access during the live demo, an **Ubuntu 24.04 LTS Server** virtual machine was provisioned in **Oracle VirtualBox 7.2.22**.

### Virtual Machine Specifications

| Parameter | Value |
|---|---|
| **VM Name** | `CineMatch-Ubuntu` |
| **Guest OS** | Ubuntu 24.04 LTS Server (Noble Numbat, official cloud image OVA) |
| **Hostname** | `cinematch-ubuntu` |
| **Memory (RAM)** | 4,096 MB (4 GB) |
| **CPU** | 4 vCPUs |
| **Virtual Disk** | 30 GB dynamic VDI (`D:\VirtualBox VMs\CineMatch-Ubuntu\cinematch-disk.vdi`) |
| **NIC 1 (Internet)** | NAT (`10.0.2.15/24`, DHCP) + SSH port forward fallback (`127.0.0.1:2222 → 22`) |
| **NIC 2 (Static Server IP)** | VirtualBox Host-Only Adapter — static IP **`192.168.56.10/24`** |
| **Storage Path on Host** | `D:\VirtualBox VMs\CineMatch-Ubuntu` |

### Automated Provisioning (`cloud-init`)

The VM was initialized automatically on first boot using a `cidata.iso` seed image containing:
- **`meta-data`**: sets `instance-id: cinematch-ubuntu-01` and `local-hostname: cinematch-ubuntu`.
- **`user-data`**: creates sudo user `ubuntu`, installs the host SSH public key (`~/.ssh/cinematch_vm_ed25519.pub`), sets password login for direct VirtualBox console access, and automatically expands the root filesystem (`growpart` + `resize_rootfs`) to use the full 30 GB disk.
- **`network-config` (Netplan v2)**: matches NIC 1 and NIC 2 by MAC address, assigning DHCP on NIC 1 (NAT) and static IP `192.168.56.10/24` on NIC 2 (Host-Only).

---

## 4. Step-by-Step Build, Configuration & Deployment

### Step 1 — Install Docker Engine, Docker Compose, and Firewall (on Ubuntu VM)

```bash
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl git ufw unzip

# Install official Docker Engine + Docker Compose plugin
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu

# Configure UFW firewall (allow SSH and HTTP only)
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw --force enable
```

Installed versions verified on the server:
- Docker Engine `29.10.2`
- Docker Compose `v5.8.1`
- UFW firewall `active` (`22/tcp` and `80/tcp` allowed)

### Step 2 — Transfer Project Files & Configure Environment Secrets

From Windows PowerShell, the project archive was uploaded via SCP:

```powershell
scp -i ~/.ssh/cinematch_vm_ed25519 "C:\Users\korayem\Desktop\Recomendation and Cloud Final Project\cinematch-team.zip" ubuntu@192.168.56.10:/home/ubuntu/cinematch-team.zip
```

On the Ubuntu server, the project was extracted to `/home/ubuntu/cinematch` and `.env` was configured with randomly generated cryptographic secrets:

```bash
unzip -q /home/ubuntu/cinematch-team.zip -d /home/ubuntu
rm -f /home/ubuntu/cinematch-team.zip
cd /home/ubuntu/cinematch

cp .env.example .env
PG_PASS=$(openssl rand -hex 16)
JWT_SEC=$(openssl rand -hex 32)
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=${PG_PASS}/" .env
sed -i "s/^JWT_SECRET=.*/JWT_SECRET=${JWT_SEC}/" .env
```

### Step 3 — Build Docker Images

```bash
cd /home/ubuntu/cinematch
docker compose build
```

This builds `cinematch-backend`, `cinematch-trainer`, and `cinematch-web` (multi-stage Vite build + Nginx image).

### Step 4 — Seed the Shared Model Volume (`cinematch_modeldata`)

To preserve the full 4,484-movie catalogue (including MovieLens 1M, TMDB posters/overviews, post-2000 releases, Egyptian cinema, and offline evaluation results) and also allow offline retraining, the raw datasets and pre-trained artifacts were copied into the Docker volume with ownership matching container user `cinematch` (UID `1000`):

```bash
docker volume create cinematch_modeldata
docker run --rm \
  -v cinematch_modeldata:/data \
  -v /home/ubuntu/cinematch/backend/data:/src_raw:ro \
  -v /home/ubuntu/cinematch/backend/artifacts:/src_art:ro \
  alpine sh -c 'mkdir -p /data/raw /data/artifacts && cp -r /src_raw/. /data/raw/ && cp -r /src_art/. /data/artifacts/ && chown -R 1000:1000 /data'
```

> **Note:** On a fresh server without pre-trained artifacts, `docker compose up -d --build` automatically runs the `trainer` service to download MovieLens 1M, evaluate/tune the hybrid weights, and train all five models into `/data/artifacts` (approx. 5–10 minutes).

### Step 5 — Start and Verify the Application Stack

```bash
cd /home/ubuntu/cinematch
docker compose up -d
docker compose ps -a
```

---

## 5. Verification Results

All containers, firewall rules, and application endpoints were verified from the Windows host via the Ubuntu server's static IP address **`192.168.56.10`**:

### Container Status (`docker compose ps -a`)

| Container | Image / Build | Service | Verified Status | Ports |
|---|---|---|---|---|
| `cinematch-db-1` | `postgres:16-alpine` | `db` | `Up (healthy)` | `5432/tcp` (internal) |
| `cinematch-trainer-1` | `cinematch-trainer` | `trainer` | `Exited (0)` | — |
| `cinematch-backend-1` | `cinematch-backend` | `backend` | `Up (healthy)` | `8000/tcp` (internal) |
| `cinematch-web-1` | `cinematch-web` | `web` | `Up (healthy)` | `0.0.0.0:80->80/tcp` |

### Functional End-to-End Checks

| Check | Endpoint | Verified Result |
|---|---|---|
| Frontend Web App (Nginx) | `GET http://192.168.56.10/` | `HTTP 200 OK` |
| Backend Health via Nginx Proxy | `GET http://192.168.56.10/api/health` | `{"status":"ok","model_loaded":true}` |
| JWT Authentication (`demo`) | `POST http://192.168.56.10/api/auth/login` | Valid JWT returned for user `demo` |
| Personalized Hybrid Recommendations | `GET http://192.168.56.10/api/recommendations/home` | `stage: hot`, `8` recommendation rows |
| Offline Evaluation Metrics | `GET http://192.168.56.10/api/evaluation` | Full ranking, RMSE/MAE, and tuned weights returned |
| Firewall Check | `sudo ufw status` | `active` — only `22/tcp` and `80/tcp` open |

---

## 6. Access URLs, Credentials & Live Demo Commands

### Web Application Access

- **Live App:** `http://192.168.56.10/`
- **Interactive Swagger API Docs:** `http://192.168.56.10/api/docs`
- **Demo Account (returning user, hot stage, 40 ratings):** `demo` / `demo-pass-123`
- **Admin Account (for Add Movie / item cold start):** `admin` / `admin-demo-pass`

### Connecting to the Ubuntu Server

- **Fast passwordless SSH from Windows PowerShell / Cursor Terminal:**
  ```powershell
  ssh cinematch-vm
  ```
- **Direct VirtualBox Console Login:** `ubuntu` / `ubuntu123`

### Useful Commands During the Live Demo

```bash
# Navigate to the deployed project
cd ~/cinematch

# Show all containers and their healthy statuses
docker compose ps -a

# Show active Docker volumes and internal network
docker volume ls
docker network ls

# Inspect live backend logs
docker compose logs --tail=30 backend

# Show Ubuntu firewall rules
sudo ufw status

# Optional: live retrain incorporating newly added web-app ratings
docker compose run --rm trainer python -m recsys.train --retrain
docker compose restart backend
```

### Starting/Stopping the VM Before & After the Demo

Because all running services use `restart: unless-stopped`, starting the VirtualBox VM automatically starts PostgreSQL, FastAPI, and Nginx without manual intervention:

```powershell
# Start VM (headless)
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" startvm "CineMatch-Ubuntu" --type headless

# Graceful shutdown when done
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" controlvm "CineMatch-Ubuntu" acpipowerbutton
```

---

## 7. Recommended Screenshots for the PDF Report

1. **VirtualBox Manager** showing the `CineMatch-Ubuntu` VM running with 4 GB RAM / 4 CPUs.
2. **Ubuntu Terminal (`ssh cinematch-vm`)** showing `ip -4 addr` (`192.168.56.10`), `sudo ufw status`, and `docker compose ps -a` with all services `healthy` and `trainer` `Exited (0)`.
3. **Browser Window** showing `http://192.168.56.10/` (address bar clearly displaying the Ubuntu server IP `192.168.56.10`) on:
   - Home page (personalized rows for `demo` and cold-start new user)
   - Approach Lab page (comparing all 5 models + hybrid weights)
   - Movie Night Wizard (knowledge-based constraints)
   - Evaluation page (RMSE/MAE and Precision/Recall/NDCG@10 tables)
   - Swagger API Docs (`http://192.168.56.10/api/docs`)

---

## 8. Viva / Individual Questions Cheat Sheet (Cloud & Docker)

- **Why containerize the app with Docker instead of installing Python, Node, and Postgres directly on Ubuntu?**
  Containerization packages every service with its exact runtime and dependencies (`python:3.13-slim`, `node:22-alpine`, `nginx:1.27-alpine`, `postgres:16-alpine`), guaranteeing identical behavior across laptops and cloud servers, isolating failures, and enabling one-command deployment (`docker compose up -d --build`).
- **Why does `frontend/Dockerfile` use a multi-stage build?**
  Stage 1 (`node:22-alpine`) has Node and npm only to compile the React app into static HTML/JS/CSS files (`dist/`). Stage 2 (`nginx:1.27-alpine`) copies only `dist/` and `nginx.conf`, leaving out Node and `node_modules` for a much smaller, faster, and more secure production image.
- **Why is Nginx placed in front of FastAPI instead of exposing Uvicorn directly on port 80?**
  Nginx efficiently serves static assets with gzip and long-term caching, handles SPA routing (`try_files`), acts as a reverse proxy forwarding `/api/` to `backend:8000` over the private Docker network, and keeps both the database (`5432`) and API (`8000`) hidden from direct external access.
- **How does Docker Compose guarantee services start in the right order?**
  Using `depends_on` combined with `healthcheck` conditions: `db` must become `healthy` (`pg_isready`), then `trainer` must finish with `service_completed_successfully` (exit `0`), then `backend` must pass `/api/health`, and only then does `web` start.
- **What happens to database data and trained models if containers are restarted or recreated?**
  Nothing is lost because PostgreSQL stores data in the named volume `cinematch_pgdata` and the recommender models live in `cinematch_modeldata`, independent of container lifecycles.
- **Why does the Ubuntu VM have two network adapters (NAT + Host-Only)?**
  NIC 1 (NAT) gives Ubuntu outbound internet access to install Docker and pull images, while NIC 2 (Host-Only) assigns a fixed IP (`192.168.56.10`) so the browser can always reach the server at the same IP address — even offline during the live demo.
- **What bug did you encounter and fix during deployment?**
  The `web` container initially reported `unhealthy` even though the app served HTTP 200 externally. Inspecting `docker inspect` health logs showed `wget http://localhost/` failed with `Connection refused` because Alpine's BusyBox resolved `localhost` to IPv6 (`::1`) while Nginx listened on IPv4 (`listen 80;`). Changing the `HEALTHCHECK` target in `frontend/Dockerfile` to `http://127.0.0.1/` resolved the issue and brought all services to `healthy`.
