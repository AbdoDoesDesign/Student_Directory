# CS353 Lab 10 – Student Directory: Report (draft)

**Student:** _name_ · **GitHub repository:** https://github.com/AbdoDoesDesign/Student_Directory

> Fill in the `[SCREENSHOT: …]` placeholders with your own screenshots, and replace the scan
> numbers in Q9 with your real results. Export to PDF (max 5 pages).

## 1. Architecture

Browser → NodePort Service `student-directory` (30080 → 5000) → Deployment (1 replica, `Recreate`)
→ Flask/gunicorn Pod. The Pod reads `APP_TITLE`/`DB_PATH` from the ConfigMap, `APP_SECRET_KEY` from
the Secret, and mounts PVC `student-directory-pvc` (bound to the hostPath PV) at `/data`.
Code → GitLab → pipeline (test → build/push → Trivy scan) → GitLab Container Registry → pulled by
Kubernetes using the `gitlab-registry` imagePullSecret.

## 2. Steps and evidence

1. **App + tests:** `pytest -v` → 4 passed. [SCREENSHOT: app in browser with one student]
2. **Docker:** `docker build -t student-directory:local .`, `docker run -p 8080:5000 …`. [SCREENSHOT]
3. **Pipeline:** all three jobs green; image `:latest` and `:<sha>` in the registry. [SCREENSHOT: pipeline] [SCREENSHOT: registry]
4. **Kubernetes:** `kubectl get deploy,pods,svc,configmap,pv,pvc` → deployment 1/1, Pod Running, PVC Bound.
   `kubectl get secret student-directory-secret` (metadata only). [SCREENSHOT]
5. **Persistence:** added a student, `kubectl delete pod -l app=student-directory`, new Pod (different
   name in the page footer) still lists the student. [SCREENSHOT before/after]
6. **Security:** masked/protected CI variables (values hidden), Trivy report, `kubectl auth can-i` results,
   `kubectl exec $POD -- id` → uid 10001, `touch /app/x` → read-only file system. [SCREENSHOTS]
7. **Backup/restore (Part H):** backup copied to the PC, DB deleted (list empty), restored (list back). [SCREENSHOT]

## 3. Problems encountered and solutions

| Problem | Solution |
|---|---|
| hostPath directory is root-owned, so the non-root app can't write the DB (`fsGroup` doesn't apply to hostPath) | initContainer with only the `CHOWN` capability runs `chown 10001 /data` |
| `readOnlyRootFilesystem` breaks gunicorn temp files and the Part H backup to `/tmp` | `emptyDir` mounted at `/tmp`; `PYTHONDONTWRITEBYTECODE=1` |
| Rolling update could open the SQLite file from two Pods | `replicas: 1` and `strategy: Recreate` |
| Private registry → `ImagePullBackOff` | Deploy token (`read_registry`) + `kubectl create secret docker-registry gitlab-registry` |
| App crashed with "no such table" after the DB file was deleted | `CREATE TABLE IF NOT EXISTS` on each connection |

## 4. Answers to the questions

1. **Why a Docker image?** It packages the code, the Python version and the dependencies into one immutable,
   versioned artifact that runs the same on a laptop, the CI Runner and Kubernetes. It removes "works on my
   machine" problems, isolates the app from the host, and is the unit Kubernetes deploys.
2. **Role of the pipeline:** on every push it automatically tests the code, builds the image, pushes it to the
   Container Registry with a traceable tag (commit SHA) and scans it. Releases become repeatable and
   auditable, and broken code never reaches the registry.
3. **ConfigMap vs Secret:** both inject key/value data as environment variables or files. A ConfigMap is for
   non-sensitive settings (the title, the DB path). A Secret is for sensitive values: it is a separate object
   type that RBAC can restrict separately, it can be encrypted at rest, and tools hide its values by default.
4. **Why Base64 isn't enough:** Base64 is an encoding, not encryption. Anyone who can read the object can
   decode it in one command (`base64 -d`). Protection comes from RBAC (who may `get secrets`), encryption at
   rest in etcd, and never committing real values to Git.
5. **PV / PVC / Pod:** the PV is the actual storage resource (here a hostPath directory, 1Gi, RWO). The PVC is
   the app's request for storage (1Gi, RWO, class `manual`). Kubernetes binds the PVC to a matching PV, and
   the Pod references only the PVC and mounts it at `/data`. This decouples the app from the storage
   implementation, and the data outlives any single Pod.
6. **How persistence was verified:** I added a student, deleted the Pod with `kubectl delete pod`, waited for
   the Deployment to create a new Pod (new name shown in the page footer and in `kubectl get pods`), and the
   student was still listed, because `/data/students.db` lives on the PV, not in the container layer.
7. **Why non-root:** if the app is compromised, the attacker gets an unprivileged UID instead of root. That
   limits damage inside the container and makes a container escape much harder. Combined with a read-only
   root filesystem and `drop: ALL` capabilities, it shrinks the attack surface.
8. **Least privilege (RBAC):** grant each user or service account only the verbs and resources it needs, in the
   narrowest scope. My `directory-viewer` can only `get/list/watch` Pods, logs, Services, Deployments,
   ConfigMaps and PVCs in `default`. It cannot read Secrets or create, modify or delete anything, as the
   `kubectl auth can-i` tests show.
9. **Scan results:** _e.g. "Trivy reported 0 CRITICAL, N HIGH, N MEDIUM, N LOW, mostly in Debian base
   packages of python:3.12-slim with no fix yet; Python packages had none."_ Improvements: rebuild regularly
   on the latest patched base image, pin and update dependencies, consider a smaller base (distroless or
   alpine) to reduce packages, and make the pipeline fail on fixable CRITICAL findings.
10. **Does a clean scan mean secure?** No. Scanners only find *known* CVEs in their database. They miss
   zero-days, bugs in our own code, insecure configuration (open ports, root user, leaked secrets) and
   runtime attacks. A scan is one layer of defence, not proof of security.
11. **Why copy the backup to the PC?** A copy inside the same Pod or PVC disappears with the same failure
   (volume deleted, node lost, accidental `rm`). Copying it outside puts it in a separate failure domain.
12. **Persistent storage vs backup:** persistent storage keeps the *current* data alive across Pod restarts. It
   faithfully keeps deletions and corruption too. A backup is an independent, point-in-time copy you can go
   back to after data loss.
13. **Why store backups separately:** so one event (disk failure, ransomware, deleted namespace, wrong
   command) can't destroy both the original and the backup. That is the idea behind the 3-2-1 rule.
14. **Why test restores:** a backup is only useful if it can be restored. Testing proves the file is complete
   and consistent, the procedure works and is documented, and shows how long recovery takes, before a real
   incident.
