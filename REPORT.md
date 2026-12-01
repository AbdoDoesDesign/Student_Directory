# CS353 Lab 10 – Student Directory: Mini-Project Report

**Student:** AbdoDoesDesign · **Date:** 1 December 2026
**Repository:** https://github.com/AbdoDoesDesign/Student_Directory
**Image:** `ghcr.io/abdodoesdesign/student_directory:latest`

## 1. Architecture

```
Browser ──> Service student-directory (NodePort 30080 -> 5000)
              └─> Deployment (1 replica, strategy Recreate) -> Pod: gunicorn + Flask, UID 10001
                    ├─ ConfigMap student-directory-config : APP_TITLE, DB_PATH
                    ├─ Secret    student-directory-secret : APP_SECRET_KEY (dummy value)
                    └─ PVC student-directory-pvc -> PV student-directory-pv (hostPath, 1Gi, RWO) at /data

Code -> GitHub -> GitHub Actions (test -> build_and_push -> container_scan) -> ghcr.io -> Kubernetes
```

The app reads its title from `APP_TITLE`, stores the database at `DB_PATH=/data/students.db`, and
reads `APP_SECRET_KEY` (the Flask session key) from the Secret. A `.gitlab-ci.yml` with the same
three stages is included for GitLab.

## 2. Steps and evidence

Full outputs are in [`docs/evidence/`](docs/evidence). Screenshots are in [`docs/screenshots/`](docs/screenshots).

**Part A – Tests**

```
$ pytest -v
tests/test_app.py::test_index_shows_title_from_env PASSED
tests/test_app.py::test_add_student_is_listed PASSED
tests/test_app.py::test_invalid_email_rejected PASSED
tests/test_app.py::test_healthz PASSED
4 passed in 0.13s
```

**Part C – Pipeline** (GitHub Actions run 46609531480, commit `54d893e`)

```
test             success  08:43:19 -> 08:43:27
build_and_push   success  08:43:28 -> 08:43:49
container_scan   success  08:43:51 -> 08:44:38
```

The image was published to `ghcr.io/abdodoesdesign/student_directory` with the tags `latest` and
`54d893e`.

**Parts D and E – Kubernetes** (k3s v1.31.4)

```
$ kubectl apply -f k8s/
configmap/student-directory-config created
deployment.apps/student-directory created
persistentvolume/student-directory-pv created
persistentvolumeclaim/student-directory-pvc created
serviceaccount/directory-viewer created
role.rbac.authorization.k8s.io/student-directory-readonly created
rolebinding.rbac.authorization.k8s.io/student-directory-readonly-binding created
secret/student-directory-secret created
service/student-directory created

$ kubectl get pv,pvc
persistentvolume/student-directory-pv   1Gi  RWO  Retain  Bound  default/student-directory-pvc  manual
persistentvolumeclaim/student-directory-pvc   Bound  student-directory-pv  1Gi  RWO  manual

$ kubectl get svc student-directory
service/student-directory   NodePort   10.43.147.109   <none>   80:30080/TCP

$ kubectl get secret student-directory-secret        # metadata only, the value is never printed
student-directory-secret   Opaque   1

$ kubectl get pod -l app=student-directory -o jsonpath='{.items[0].spec.containers[0].env}'
[{"name":"APP_SECRET_KEY","valueFrom":{"secretKeyRef":{"key":"APP_SECRET_KEY","name":"student-directory-secret"}}}]
```

The Pod receives the Secret by reference only, so its value never appears in the Pod spec.

> **Environment note:** the cluster accepted every manifest and bound the PVC. However, the
> sandboxed machine it ran on could not start any container sandboxes, including Kubernetes' own
> CoreDNS. So the Pod-level checks below were run with Docker on the same CI-built image, with the
> same restrictions as the Deployment: UID 10001, read-only root filesystem, all capabilities dropped,
> no privilege escalation, a writable `/tmp`, and a persistent volume at `/data`.

**Persistence across container replacement** (the same test as deleting the Pod)

```
$ docker exec sd hostname            -> 4b3ba74bae42   (2 students added)
$ docker rm -f sd && docker run ... ghcr.io/abdodoesdesign/student_directory:latest
$ docker exec sd hostname            -> 9004054d8294   (new container)
$ curl -s http://localhost:8080/ | grep -oE 'Students \([0-9]+\)|Ada Lovelace|Alan Turing'
Students (2)
Ada Lovelace
Alan Turing
```

![App after the container was replaced: the same 2 students, new container ID in the footer](docs/screenshots/02-after-container-replaced.png)

## 3. Security (Part F)

**F1 – Credentials.** The pipeline logs in to ghcr.io with the automatic `GITHUB_TOKEN` secret
(`--password-stdin`, masked in logs). No password or token is in the repository. The GitLab version
uses the predefined `CI_REGISTRY_*` variables. The Kubernetes pull secret is created from the
command line with `read -rs`, never committed.

**F2 – Image scan (Trivy 0.58.1).**

| Scan | OS packages (Debian 13.8) | Python packages |
|---|---|---|
| Before | 218 (LOW 84, MEDIUM 80, HIGH 54, CRITICAL 0) | 4 (LOW 2, MEDIUM 1, HIGH 1, CRITICAL 0) |
| After fixes | 217 (LOW 84, MEDIUM 80, HIGH 53, CRITICAL 0) | 0 |

Findings and actions:

* **Flask 3.1.2:** CVE-2026-27205 (LOW). Fixed by upgrading to Flask 3.1.3.
* **setuptools 70.3.0:** CVE-2025-47273 (HIGH), CVE-2026-59890 (MEDIUM) and GHSA-xmj3-9gf7-h52w
  (LOW). This copy was bundled inside pip. Fixed by uninstalling pip and setuptools from the runtime
  image, since the app doesn't need them.
* **libzstd1:** CVE-2026-124851 (HIGH). Fixed by adding `apt-get upgrade` to the Dockerfile.
* **The remaining 53 HIGH findings** are in Debian base packages (for example util-linux libraries)
  that have no fixed version yet. Next steps: rebuild regularly to pick up Debian patches, and
  consider a distroless or smaller base image to remove unused packages.

**F3 – RBAC (least privilege).**

```
$ for c in ...; do kubectl auth can-i $c --as=system:serviceaccount:default:directory-viewer; done
list pods            yes
get deployments      yes
get configmaps       yes
get secrets          no
create pods          no
delete deployments   no
update configmaps    no

$ kubectl delete deployment student-directory --as=system:serviceaccount:default:directory-viewer
Error from server (Forbidden): deployments.apps "student-directory" is forbidden: User
"system:serviceaccount:default:directory-viewer" cannot delete resource "deployments" ...
```

**F4 – Security context.**

```
$ kubectl get deploy student-directory -o jsonpath='{...securityContext}'
{"fsGroup":10001,"runAsGroup":10001,"runAsNonRoot":true,"runAsUser":10001,"seccompProfile":{"type":"RuntimeDefault"}}
{"allowPrivilegeEscalation":false,"capabilities":{"drop":["ALL"]},"readOnlyRootFilesystem":true}

$ docker exec sd id
uid=10001(app) gid=10001(app) groups=10001(app)
$ docker exec sd touch /app/test
touch: cannot touch '/app/test': Read-only file system
```

**F5 – Secret.** `k8s/secret.yaml` contains a dummy classroom value. Real values would be created
with `kubectl create secret` and protected with RBAC (the viewer role can't read Secrets) and
encryption at rest.

## 4. Backup and restore (Part H)

```
$ docker exec sd python -c "import sqlite3; src=sqlite3.connect('/data/students.db'); ..."   # backup to /tmp
$ docker exec sd cat /tmp/students-backup.db > ./students-backup.db
-rw-r--r-- 1 root root 12288 Dec  1 08:53 students-backup.db
$ docker exec sd rm /data/students.db           -> page shows "Students (0)"
$ docker exec -i sd sh -c 'cat > /data/students.db' < students-backup.db
                                                -> page shows "Students (2)": Ada Lovelace, Alan Turing
```

![After the restore: both students are back](docs/screenshots/04-after-restore.png)

## 5. Problems encountered and solutions

| Problem | Solution |
|---|---|
| The hostPath directory is root-owned, so the non-root app can't write (`fsGroup` doesn't apply to hostPath) | An initContainer with only the `CHOWN` capability runs `chown 10001 /data` |
| `readOnlyRootFilesystem` breaks gunicorn temp files and the backup to `/tmp` | `emptyDir` at `/tmp`; `PYTHONDONTWRITEBYTECODE=1` |
| A rolling update could open the SQLite file from two Pods | `replicas: 1` and `strategy: Recreate` |
| A deleted DB file caused "no such table" errors | `CREATE TABLE IF NOT EXISTS` on every connection |
| Trivy flagged Flask, setuptools and libzstd1 | Upgraded Flask, removed pip/setuptools, added `apt-get upgrade` |
| `docker cp` can't read files from a tmpfs `/tmp` | Copied the backup with `docker exec … cat` (`kubectl cp` uses exec + tar, so it works in Kubernetes) |
| ghcr.io requires lowercase image names, but the repo is `Student_Directory` | Image path hard-coded in lowercase: `ghcr.io/abdodoesdesign/student_directory` |

## 6. Answers to the questions

1. **Why a Docker image?** It packages the code, the Python version and the dependencies into one
   immutable, versioned artifact that runs the same on a laptop, the CI runner and Kubernetes. It
   isolates the app from the host and is the unit Kubernetes deploys.
2. **Role of the pipeline:** on every push it tests the code, builds the image, pushes it to the
   registry with a traceable tag (the commit SHA) and scans it. Releases are repeatable, and broken
   code never reaches the registry.
3. **ConfigMap vs Secret:** both inject key/value data as environment variables or files. A ConfigMap
   holds non-sensitive settings (the title, the DB path). A Secret holds sensitive values: RBAC can
   restrict it separately, it can be encrypted at rest, and tools hide its values by default.
4. **Why Base64 isn't enough:** Base64 is an encoding, not encryption. Anyone who can read the object
   can decode it with `base64 -d`. Protection comes from RBAC, encryption at rest, and keeping real
   values out of Git.
5. **PV / PVC / Pod:** the PV is the actual storage (a 1Gi hostPath, RWO). The PVC is the app's
   request for storage. Kubernetes binds the PVC to a matching PV (both show `Bound`), and the Pod
   mounts only the PVC at `/data`, so the data outlives any single Pod.
6. **How persistence was verified:** I added two students, replaced the running container (the
   container ID in the footer changed from 4b3ba74bae42 to 9004054d8294), and both students were
   still listed, because the database lives on the volume.
7. **Why non-root:** a compromised app gets an unprivileged UID instead of root, which limits damage
   and makes a container escape harder. Combined with a read-only filesystem and no capabilities, the
   attack surface is small.
8. **Least privilege:** give each identity only the verbs and resources it needs, in the narrowest
   scope. `directory-viewer` can only get/list/watch selected resources in `default`. It cannot read
   Secrets or change anything, as the `can-i` and `Forbidden` outputs show.
9. **Scan results:** see F2. The first scan found 4 Python vulnerabilities (1 HIGH) and 54 HIGH OS
   findings. After the fixes, no Python vulnerabilities remain, and the 53 remaining HIGH findings
   have no fix released yet. Improvements: rebuild regularly, use a slimmer base image, and fail
   the pipeline on fixable CRITICAL findings.
10. **Does a clean scan mean secure?** No. Scanners only find known CVEs in their database. They miss
    zero-days, bugs in our own code, misconfiguration and runtime attacks.
11. **Why copy the backup off the Pod?** A copy on the same Pod or volume is lost in the same failure.
    Copying it to another machine puts it in a separate failure domain.
12. **Persistent storage vs backup:** persistent storage keeps the current data across restarts,
    including mistakes such as deletions. A backup is an independent point-in-time copy to recover
    from.
13. **Why store backups separately:** so one event (disk failure, ransomware, a wrong command) can't
    destroy both copies. That is the idea behind the 3-2-1 rule.
14. **Why test restores:** a backup is only useful if it restores. The test showed the file was
    complete (both students came back) and the procedure works.
