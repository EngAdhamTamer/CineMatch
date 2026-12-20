# CineMatch — Complete Project, Cloud Deployment & Demo Master Summary

This document provides a single, comprehensive reference covering **everything built, configured, debugged, verified, and packaged** for the CineMatch Hybrid Movie Recommender System & Cloud Deployment final project.

---

## 1. Executive Overview & Quick Access

CineMatch is an end-to-end hybrid movie recommendation web platform deployed as a **four-container Docker Compose stack** inside an **Ubuntu 24.04.5 LTS Server virtual machine** running on **Oracle VirtualBox 7.2.22**, reachable locally at a fixed IP address even without internet access.

| Resource / Credential | Value | Notes |
|---|---|---|
| **Live Web Application** | `http://192.168.56.10/` | Served by Nginx (`web` container) over Host-Only network |
| **Interactive API Docs (Swagger)** | `http://192.168.56.10/api/docs` | Proxied by Nginx (`/api/*`) to FastAPI backend |
| **App Demo User Login** | `demo` / `demo-pass-123` | Returning user (`hot` stage, 40 ratings) |
| **App Admin Login** | `admin` / `admin-demo-pass` | Admin access (e.g., adding new movies / item cold start) |
| **Passwordless SSH (PowerShell)** | `ssh cinematch-vm` | Uses ED25519 key `~/.ssh/cinematch_vm_ed25519` |
| **Ubuntu Console Login (VirtualBox)** | `ubuntu` / `ubuntu123` | Direct black-screen server login inside VirtualBox |
| **Ubuntu Deployed Project Path** | `/home/ubuntu/cinematch` (`~/cinematch`) | Contains `docker-compose.yml` and `.env` |
| **Windows Project Workspace** | `C:\Users\korayem\Cursor_Project\Recommendation and Cloud Final Project` | Source code, reports, PDF, and quick guides |
| **VirtualBox VM Disk Folder** | `D:\VirtualBox VMs\CineMatch-Ubuntu` | Contains `CineMatch-Ubuntu.vbox`, `cinematch-disk.vdi`, `cidata.iso` |

---

## 2. Phase 1 — Project Workspace & Application Architecture

1. **Workspace Extraction & Environment Verification:**
   - Extracted `cinematch-team.zip` into `C:\Users\korayem\Cursor_Project\Recommendation and Cloud Final Project`.
   - Verified `.env` configuration and Python 3.13 `.venv` environment on Windows.

2. **Full-Stack Hybrid Recommender System:**
   - **Catalogue & Data:** Built around MovieLens 1M combined with an expanded `4,484`-movie catalogue (including TMDB posters/overviews, post-2000 releases, and Egyptian cinema).
   - **Five Recommender Approaches:**
     1. Demographic Filtering (`backend/recsys/models/demographic.py`)
     2. Knowledge-Based Filtering / Movie Night Wizard (`backend/recsys/models/knowledge.py`)
     3. Content-Based Filtering (`backend/recsys/models/content.py`)
     4. Collaborative Filtering (`backend/recsys/models/collaborative.py`)
     5. Matrix Factorization / SVD (`backend/recsys/models/mf.py`)
   - **Hybrid Engine & Cold Start (`backend/recsys/hybrid.py`, `backend/recsys/engine.py`):** Dynamically blends model scores and handles user cold start through the interactive preference wizard as well as item cold start when new movies are added.
   - **Backend (`backend/`):** FastAPI REST API + JWT authentication + SQLAlchemy/PostgreSQL persistence + Uvicorn server on internal port `8000`.
   - **Frontend (`frontend/`):** React + Vite single-page application compiled into static assets and served via Nginx (`1.27-alpine`).

---

## 3. Phase 2 — Ubuntu 24.04.5 LTS Server VM Provisioning (VirtualBox 7.2.22)

To match real Linux cloud server deployment while keeping the live demo 100% reliable offline without depending on campus/venue Wi-Fi, an **Ubuntu 24.04.5 LTS Server** VM was provisioned locally in **Oracle VirtualBox 7.2.22**:

| Parameter | Configured Value |
|---|---|
| **VM Name & Hostname** | `CineMatch-Ubuntu` / `cinematch-ubuntu` |
| **Operating System** | Ubuntu 24.04.5 LTS Server (Noble Numbat, 64-bit, no desktop GUI) |
| **Compute & Storage** | 4,096 MB (4 GB) RAM, 4 vCPUs, 30 GB dynamic VDI (`cinematch-disk.vdi`) |
| **NIC 1 (Outbound Internet)** | NAT (`10.0.2.15/24`, DHCP) + SSH port forwarding (`127.0.0.1:2222 -> 22`) |
| **NIC 2 (Fixed Demo Server IP)** | VirtualBox Host-Only Adapter — static IP `192.168.56.10/24` |
| **Automated Provisioning** | `cidata.iso` (`cloud-init`: `meta-data`, `user-data`, `network-config` Netplan v2) |
| **Root Filesystem Expansion** | Automatic `growpart` + `resize_rootfs` to use the full 30 GB disk |
| **SSH Configuration** | ED25519 key `~/.ssh/cinematch_vm_ed25519` authorized for `ubuntu`, aliased as `cinematch-vm` |

---

## 4. Phase 3 — Docker Containerization & Cloud Deployment on Ubuntu

All installation, security hardening, image builds, and persistent volumes were configured inside the Ubuntu Server VM:

1. **System Packages, Docker Engine & UFW Firewall:**
   ```bash
   sudo apt-get update -y
   sudo apt-get install -y ca-certificates curl git ufw unzip
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker ubuntu
   sudo ufw allow 22/tcp
   sudo ufw allow 80/tcp
   sudo ufw --force enable
   ```
   - Verified versions: **Docker Engine `29.10.2`**, **Docker Compose `v5.8.1`**, and **UFW `active`** (only SSH `22/tcp` and HTTP `80/tcp` exposed).

2. **Project Upload & Cryptographic Secret Generation:**
   - Transferred archive to Ubuntu via `scp` and extracted to `/home/ubuntu/cinematch`.
   - Generated fresh random runtime secrets in `.env` using `openssl rand -hex 16` (`POSTGRES_PASSWORD`) and `openssl rand -hex 32` (`JWT_SECRET`).

3. **Multi-Container Architecture & Startup Ordering (`docker-compose.yml`):**
   - **`db` (`postgres:16-alpine`):** Relational database on internal port `5432`, healthchecked by `pg_isready`, `restart: unless-stopped`.
   - **`trainer` (`./backend`, `python:3.13-slim`):** One-shot ML training job (`python -m recsys.train`, `restart: "no"`), waits for `db` healthy, exits with code `0`.
   - **`backend` (`./backend`, `python:3.13-slim`):** FastAPI + hybrid recommender (`model.joblib`), internal port `8000`, waits for `db` healthy and `trainer` `Exited (0)`, healthchecked via `/api/health`, `restart: unless-stopped`.
   - **`web` (`./frontend`, `node:22-alpine` -> `nginx:1.27-alpine`):** Multi-stage production Vite build served on host port `80`, reverse-proxies `/api/` to `http://backend:8000`, handles React SPA routing (`try_files $uri /index.html`), `restart: unless-stopped`.

4. **Volume Seeding & End-to-End Verification:**
   - Seeded `cinematch_modeldata` with `/data/raw` and `/data/artifacts` owned by UID/GID `1000:1000` (`cinematch` non-root container user).
   - Verified HTTP `200 OK` on `http://192.168.56.10/`, `{"status":"ok","model_loaded":true}` on `/api/health`, authenticated JWT login for `demo`, and `stage: hot` / `8` recommendation rows on `/api/recommendations/home`.

---

## 5. Phase 4 — Real Issues Diagnosed & Fixed

| # | Symptom Observed | Root Cause Diagnosed | Fix Applied & Verified |
|---|---|---|---|
| **1** | `web` container stayed `unhealthy` even though Nginx served HTTP 200 externally | Alpine BusyBox `wget` resolved `http://localhost/` to IPv6 (`::1`) while Nginx listened on IPv4 (`listen 80;`) | Updated `HEALTHCHECK` target in `frontend/Dockerfile` from `http://localhost/` to `http://127.0.0.1/`; all running services reached `healthy` |
| **2** | Browser login failed immediately after booting the VM (`502 Bad Gateway` on `/api/auth/login`) | `web` starts in ~1s while `backend` needs ~15–25s after VM boot to finish loading `model.joblib` into memory | Verified startup timing in container logs (`Loading recommender from /data/artifacts/model.joblib`); waiting ~20–30s after VM start allows immediate login |
| **3** | Double-clicking `CineMatch-Ubuntu` or clicking `Show` in VirtualBox Manager opened no visible window | `VBoxSVC.exe` had originally been spawned from a background agent desktop (`WinSta0\exebox-...`) instead of the user's interactive Windows desktop (`WinSta0\Default`) | Gracefully shut down the VM (`sudo poweroff`), waited for `VirtualBoxVM` to exit cleanly, cleared `VirtualBox` and background `VBoxSVC`, and verified the Ubuntu black console opens visibly when started from the desktop |

---

## 6. Phase 5 — How Containers Work & What Happens When Stopped

1. **Why Containers Are Used:** Each of the 4 application components runs inside an isolated container with its exact runtime dependencies pinned (`PostgreSQL 16`, `Python 3.13`, `Nginx 1.27`), guaranteeing identical execution across laptops and servers with zero host dependency conflicts.
2. **What Happens When You Run `docker compose down`:**
   - All running containers (`web`, `backend`, `db`) stop immediately and `http://192.168.56.10/` goes offline.
   - **No database records or trained models are deleted**, because PostgreSQL data lives in named volume `cinematch_pgdata` and ML artifacts live in `cinematch_modeldata`.
   - Running `docker compose up -d` restores the entire application stack within ~15–20 seconds with all accounts, added movies, and user ratings intact.
   - **Important Safety Warning:** Never run `docker compose down -v` unless you intentionally want to wipe both persistent volumes.
3. **Auto-Start After VM Reboot:** Because `db`, `backend`, and `web` use `restart: unless-stopped`, starting `CineMatch-Ubuntu` in VirtualBox automatically brings the Docker stack back online without needing manual commands.

---

## 7. Phase 6 — Complete Command Reference

### Method A: Windows PowerShell (SSH — Recommended for Live Demo)
```powershell
# 1. Connect to Ubuntu VM (passwordless via ~/.ssh/config alias)
ssh cinematch-vm

# 2. Navigate to the deployed Docker Compose stack inside Ubuntu
cd cinematch

# 3. Inspect container health and status
docker compose ps -a

# 4. Stop and restart containers safely (preserves all data)
docker compose down
docker compose up -d

# 5. View backend API logs & firewall/network proof
docker compose logs --tail=30 backend
sudo ufw status
ip -4 addr

# 6. Return to Windows PowerShell
exit
```

### Method B: Direct Ubuntu Console Inside VirtualBox Window
1. Open **Oracle VirtualBox** -> select `CineMatch-Ubuntu` -> click **Start**.
2. Wait ~20–30 seconds for boot & model loading.
3. Click inside the black console window, press `Enter`, and log in with `ubuntu` / `ubuntu123` (Linux hides password characters as you type).
4. Run `cd cinematch` followed by `docker compose ps -a` (or short form `docker ps -a`).
5. Press **Right `Ctrl`** on the keyboard at any time to release the mouse cursor back to Windows.

### Optional Live Retrain Command (Incorporating New Web Ratings)
```bash
cd ~/cinematch
docker compose run --rm trainer python -m recsys.train --retrain
docker compose restart backend
```

---

## 8. Phase 7 — Complete Deliverables & File Index

All project files and generated deliverables are organized cleanly inside `C:\Users\korayem\Cursor_Project\Recommendation and Cloud Final Project`:

| Deliverable File | Format | Purpose & Status |
|---|---|---|
| `CineMatch_Final_Report.pdf` | PDF (10 A4 pages, 10,462.3 KB) | Formal submission report covering dataset, architecture, all 5 approaches, hybrid/cold start, offline evaluation charts, Docker/Ubuntu deployment logs, 6 live UI/Swagger screenshots, and 10–15 min demo walkthrough |
| `report\CineMatch_Final_Report.html` | HTML source | Editable report source with `[Student 1 Full Name]`..`[Student 8 Full Name]` and `[ID 1]`..`[ID 8]` cover placeholders |
| `report\build_pdf.ps1` | PowerShell script | One-command headless PDF rebuild script after adding student names/IDs |
| `report\screenshots\01_home.png` .. `06_swagger.png` | 6 PNG screenshots | Live authenticated UI, Wizard, Approach Lab, Movie Detail (`2571`), Evaluation, and Swagger screenshots captured from `http://192.168.56.10/` |
| `CLOUD_DEPLOYMENT.md` | Markdown | Full cloud architecture, Docker configuration review, Ubuntu VM provisioning steps, verification tables, and viva Q&A cheat sheet |
| `CineMatch_Run_Guide.png` | High-res PNG poster | Bilingual visual quick-start & command poster for PowerShell (`ssh cinematch-vm`), VirtualBox Ubuntu console, credentials, container roles, and data safety rule |
| `PROJECT_COMPLETE_SUMMARY.md` | Markdown | This complete chronological master summary of the entire project |
| `PROJECT_COMPLETE_SUMMARY.pdf` | Formatted PDF | Print-ready PDF edition of the master summary embedding the visual Run Guide poster |

### Final Checklist Before Submission
1. Open `report\CineMatch_Final_Report.html`, replace `[Student 1 Full Name]`..`[Student 8 Full Name]` and `[ID 1]`..`[ID 8]` with the 8 team members' names and IDs, and save.
2. Run `powershell -ExecutionPolicy Bypass -File .\report\build_pdf.ps1` to regenerate `CineMatch_Final_Report.pdf`.
3. For the live presentation, start `CineMatch-Ubuntu` in VirtualBox, wait ~20–30 seconds, open `http://192.168.56.10/` in Chrome, and open Windows PowerShell (`ssh cinematch-vm`) alongside it to demonstrate Docker containers live.
