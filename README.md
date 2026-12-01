# Student Directory – CS353 Lab 10 Mini-Project

A small Flask + SQLite web app, packaged with Docker, built and scanned by a CI/CD pipeline,
and deployed on Kubernetes with a ConfigMap, a Secret, a PV/PVC, RBAC and a hardened
security context.

* **Repository:** https://github.com/AbdoDoesDesign/Student_Directory
* **Container image:** `ghcr.io/abdodoesdesign/student_directory:latest` (public)
* **Report:** [REPORT.md](REPORT.md) · **Evidence:** [docs/evidence](docs/evidence) · **Screenshots:** [docs/screenshots](docs/screenshots)

```
.
├── app.py                     Flask app: APP_TITLE, DB_PATH and APP_SECRET_KEY come from env
├── requirements.txt           Flask 3.1.3, gunicorn 23.0.0 (requirements-dev.txt adds pytest)
├── tests/test_app.py          4 pytest tests run by CI
├── Dockerfile                 python:3.12-slim, security updates, non-root UID 10001, no pip at runtime
├── .github/workflows/ci.yml   GitHub Actions: test -> build_and_push (ghcr.io) -> container_scan (Trivy)
├── .gitlab-ci.yml             The same pipeline for GitLab (registry.gitlab.com), used if mirrored to GitLab
└── k8s/                       configmap, secret, pv, pvc, deployment, service, rbac
```

All commands below are for a Linux shell (Ubuntu/Debian), run from the repository root.

## 1. Get the code

```bash
git clone https://github.com/AbdoDoesDesign/Student_Directory.git
```

```bash
cd Student_Directory
```

## 2. Part A – Run and test locally

```bash
python3 -m venv .venv && source .venv/bin/activate
```

```bash
pip install -r requirements-dev.txt
```

```bash
pytest -v
```

```bash
APP_TITLE="My Student Directory" python app.py
```

Open http://localhost:5000. Without `DB_PATH` the database is `students.db` next to `app.py`.

## 3. Part B – Docker

```bash
docker build -t student-directory:local .
```

```bash
docker volume create sd-data
```

```bash
docker run -d --name sd -p 8080:5000 -e APP_TITLE="Docker Student Directory" -v sd-data:/data student-directory:local
```

Open http://localhost:8080. Remove the container with `docker rm -f sd`. The data stays in the
`sd-data` volume, not in the container's writable layer.

## 4. Part C – CI/CD pipeline

Every push to `main` runs `.github/workflows/ci.yml` (see the **Actions** tab):

| Job | What it does |
|---|---|
| `test` | Installs the dependencies and runs `pytest` |
| `build_and_push` | Builds the image and pushes `:latest` and `:<short-sha>` to `ghcr.io/abdodoesdesign/student_directory` |
| `container_scan` | Runs Trivy on the pushed image, prints a severity table and uploads `trivy-report.json` as an artifact |

**F1 – credentials:** the registry login uses the automatic `GITHUB_TOKEN` secret, so no password is
stored in the repository. Any extra credential goes in *Settings → Secrets and variables → Actions*,
and GitHub masks secret values in job logs. On GitLab, `.gitlab-ci.yml` uses the predefined
`CI_REGISTRY_USER` and `CI_REGISTRY_PASSWORD` variables, and extra credentials go in
*Settings → CI/CD → Variables* with **Masked** and **Protected** enabled.

## 5. Parts D and E – Kubernetes

The image is public, so no pull credentials are needed. The Deployment still references an
`imagePullSecret` named `registry-credentials` for when the package is private. To create it, use a
GitHub token with the `read:packages` scope. `read -rs` keeps the token out of your shell history:

```bash
read -rsp "GitHub token (read:packages): " GHCR_TOKEN && echo
```

```bash
kubectl create secret docker-registry registry-credentials --docker-server=ghcr.io --docker-username=AbdoDoesDesign --docker-password="$GHCR_TOKEN"
```

Deploy and check:

```bash
kubectl apply -f k8s/
```

```bash
kubectl rollout status deployment/student-directory
```

```bash
kubectl get deploy,pods,svc,configmap,pv,pvc
```

```bash
kubectl get secret student-directory-secret
```

Open http://localhost:30080 (NodePort), or forward a port and open http://localhost:8080:

```bash
kubectl port-forward svc/student-directory 8080:80
```

**Persistence test:** add a student, then delete the Pod and wait for its replacement. The student is
still listed, and the page footer shows the new Pod name.

```bash
kubectl delete pod -l app=student-directory
```

```bash
kubectl get pods -w
```

## 6. Part F – Security

| Task | Implementation |
|---|---|
| F1 Pipeline credentials | `GITHUB_TOKEN` / GitLab predefined variables; nothing secret in Git |
| F2 Image scanning | Trivy in the `container_scan` job; findings fixed in the `Dockerfile` (see the report) |
| F3 RBAC | `k8s/rbac.yaml`: ServiceAccount `directory-viewer` with a read-only Role and no access to Secrets |
| F4 Security context | UID/GID 10001, `runAsNonRoot`, `readOnlyRootFilesystem`, `capabilities.drop: [ALL]`, `allowPrivilegeEscalation: false`, seccomp `RuntimeDefault` |
| F5 Secrets | `k8s/secret.yaml` holds a dummy classroom value only |

RBAC test:

```bash
SA=system:serviceaccount:default:directory-viewer
```

```bash
for c in "list pods" "get deployments" "get secrets" "create pods" "delete deployments"; do echo "$c: $(kubectl auth can-i $c --as=$SA)"; done
```

```bash
kubectl delete deployment student-directory --as=$SA
```

Security context test:

```bash
POD=$(kubectl get pods -l app=student-directory -o jsonpath="{.items[0].metadata.name}")
```

```bash
kubectl exec $POD -- id
```

```bash
kubectl exec $POD -- touch /app/test
```

## 7. Part H – Backup and restore

```bash
POD=$(kubectl get pods -l app=student-directory -o jsonpath="{.items[0].metadata.name}")
```

```bash
kubectl exec $POD -- python -c "import sqlite3; src=sqlite3.connect('/data/students.db'); dst=sqlite3.connect('/tmp/students-backup.db'); src.backup(dst); dst.close(); src.close()"
```

```bash
kubectl cp "$POD:/tmp/students-backup.db" ./students-backup.db
```

```bash
kubectl exec $POD -- rm /data/students.db
```

```bash
kubectl cp ./students-backup.db "$POD:/data/students.db"
```

`/tmp` is a writable `emptyDir`, so the backup works even with a read-only root filesystem.
`*.db` files are ignored by Git, so the backup is never committed.

## 8. Design notes

* **One replica + `strategy: Recreate`:** SQLite on a ReadWriteOnce volume must never be opened by two
  Pods at once, including during a rolling update.
* **hostPath is root-owned and ignores `fsGroup`:** a short-lived `initContainer` (busybox, only the
  `CHOWN` capability) gives `/data` to UID 10001, so the app container stays non-root.
* **Read-only root filesystem:** `/tmp` is an `emptyDir` for gunicorn and the backup, and
  `PYTHONDONTWRITEBYTECODE=1` stops Python from writing `.pyc` files.
* **Deleted database file (Part H):** the app runs `CREATE TABLE IF NOT EXISTS` on each connection, so
  it shows an empty list instead of crashing, and picks up the restored file on the next request.
* **hostPath storage** is for a local teaching cluster only, and persistent storage is not a backup.
