# Student Directory – CS353 Lab 10 Mini-Project

A small Flask + SQLite app, packaged with Docker, built by GitLab CI/CD, and deployed on
Docker Desktop Kubernetes with a ConfigMap, a Secret, a PV/PVC and security hardening.

```
student-directory/
├── app.py                 Flask app (APP_TITLE, DB_PATH, APP_SECRET_KEY from env)
├── requirements.txt       runtime deps   (requirements-dev.txt adds pytest)
├── tests/test_app.py      pytest tests used by the CI "test" job
├── Dockerfile             python:3.12-slim, non-root UID 10001, gunicorn
├── .gitlab-ci.yml         test -> build_and_push -> container_scan (Trivy)
└── k8s/                   configmap, secret, pv, pvc, deployment, service, rbac
```

> Commands below are for **PowerShell** on Windows with Docker Desktop (Kubernetes enabled).

## Part A – Run locally

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest -v
$env:APP_TITLE = "My Student Directory"; python app.py   # http://localhost:5000
```

## Part B – Docker

```powershell
docker build -t student-directory:local .
docker volume create sd-data
docker run -d --name sd -p 8080:5000 -e APP_TITLE="Docker Student Directory" -v sd-data:/data student-directory:local
# open http://localhost:8080, add a student
docker rm -f sd     # without the volume, data in the writable layer would be lost here
```

## Part C – GitLab CI/CD

```powershell
git init; git add .; git commit -m "Student Directory mini-project"
git branch -M main
git remote add origin https://gitlab.com/<group>/student-directory.git
git push -u origin main
```

The pipeline (`.gitlab-ci.yml`) runs:

| Stage | Job | What it does |
|---|---|---|
| test  | `test`            | `pip install` + `pytest` |
| build | `build_and_push`  | Docker-in-Docker build, push `:<sha>` and `:latest` to the project registry |
| scan  | `container_scan`  | Trivy scan of the pushed image, JSON report saved as an artifact |

Registry login uses GitLab's **predefined** variables (`CI_REGISTRY_USER`, `CI_REGISTRY_PASSWORD`),
so no credential is in the repo. If your Runner has no privileged Docker-in-Docker support, use the
alternative your teacher gives you and note it in the report.

**F1 – CI/CD variables:** any extra credential (for example a deploy token) goes in
*Settings → CI/CD → Variables* with **Masked** and **Protected** enabled, and is used in the
pipeline as `$NAME`.

## Part D/E – Kubernetes

1. Create a GitLab **Deploy token** (*Settings → Repository → Deploy tokens*, scope `read_registry`).
2. Create the pull secret from the CLI (it is never committed):

```powershell
kubectl create secret docker-registry gitlab-registry `
  --docker-server=registry.gitlab.com `
  --docker-username=<deploy-token-username> `
  --docker-password=<deploy-token-value>
```

3. Put your image path in `k8s/deployment.yaml` (`image: registry.gitlab.com/<group>/student-directory:latest`), then:

```powershell
kubectl apply -f k8s/
kubectl get deploy,pods,svc,configmap,pv,pvc
kubectl get secret student-directory-secret        # metadata only, never -o yaml in screenshots
kubectl describe pod -l app=student-directory      # shows env from ConfigMap/Secret by reference only
```

Open **http://localhost:30080** (NodePort), or use
`kubectl port-forward svc/student-directory 8080:80` and open http://localhost:8080.

**Check that data survives Pod recreation:**

```powershell
# add a student in the browser, then:
kubectl delete pod -l app=student-directory
kubectl get pods -w        # wait for the new Pod to be Running, then refresh: the student is still there
```

The footer of the page shows the Pod name, so screenshots before/after prove it is a new Pod.

## Part F – Security

| Task | Where |
|---|---|
| F1 CI/CD variables | Predefined registry variables plus masked/protected custom variables (see Part C) |
| F2 Image scan | `container_scan` job log + `trivy-report.json` artifact |
| F3 RBAC | `k8s/rbac.yaml`: ServiceAccount `directory-viewer`, read-only Role, no Secrets |
| F4 Security context | `k8s/deployment.yaml`: UID 10001, `runAsNonRoot`, `readOnlyRootFilesystem`, `drop: ALL`, no privilege escalation, seccomp `RuntimeDefault` |
| F5 Secret | `k8s/secret.yaml` holds a **dummy** value only |

**RBAC test:**

```powershell
$SA = "system:serviceaccount:default:directory-viewer"
kubectl auth can-i list pods        --as=$SA   # yes
kubectl auth can-i get deployments  --as=$SA   # yes
kubectl auth can-i get secrets      --as=$SA   # no
kubectl auth can-i create pods      --as=$SA   # no
kubectl auth can-i delete deployments --as=$SA # no
kubectl get pods --as=$SA                      # works
kubectl delete pod -l app=student-directory --as=$SA   # Error: Forbidden
```

**Security context check:**

```powershell
$POD = kubectl get pods -l app=student-directory -o jsonpath="{.items[0].metadata.name}"
kubectl exec $POD -- id                       # uid=10001(app)
kubectl exec $POD -- touch /app/test          # Read-only file system
```

**Local scan (optional):** `docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.58.1 image student-directory:local`

## Part H – Backup and restore

Use the commands from the lab sheet as they are: the label is `app=student-directory`, the DB is
`/data/students.db`, and `/tmp` is a writable `emptyDir`, so the backup to `/tmp` works even with a
read-only root filesystem.

## Design notes / problems solved

* **One replica + `strategy: Recreate`**: SQLite on a ReadWriteOnce volume must never be opened by two
  Pods at once, including during a rolling update.
* **hostPath is root-owned and ignores `fsGroup`**: a tiny `initContainer` (busybox, only the `CHOWN`
  capability) gives `/data` to UID 10001 so the main container can stay non-root.
* **Read-only root filesystem**: gunicorn needs a writable temp dir, so `/tmp` is an `emptyDir` and
  `PYTHONDONTWRITEBYTECODE=1` stops Python from writing `.pyc` files.
* **DB file deleted (Part H3)**: the app runs `CREATE TABLE IF NOT EXISTS` on every connection, so it
  shows an empty list instead of crashing, and the restored file is picked up on the next request.
