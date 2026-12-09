# Three-Tier Kubernetes App: Frontend + API + PostgreSQL

A small, runnable learning project that demonstrates Kubernetes Pods, Deployments,
Services, ConfigMaps, Secrets, persistent storage, probes, and configuration updates.

## Architecture

Browser -> frontend Service (Nginx) -> backend Service (Flask API) -> PostgreSQL Service
                                                   |
                                      ConfigMap + Secret injected as env vars

The frontend proxies `/api/*` to `backend:5000`, so the browser only needs one
reachable endpoint. PostgreSQL data is stored on a PVC.

## Prerequisites (Ubuntu)

- Docker Engine
- kubectl
- A local Kubernetes cluster such as Minikube or kind
- For Minikube: `minikube start --driver=docker`

Check:
```bash
docker version
kubectl version --client
kubectl get nodes
```

## 1. Build and load the images

From the repository root:

```bash
docker build -t three-tier-frontend:1.0 ./frontend
docker build -t three-tier-backend:1.0 ./backend
```

For Minikube:
```bash
minikube image load three-tier-frontend:1.0
minikube image load three-tier-backend:1.0
```

For kind:
```bash
kind load docker-image three-tier-frontend:1.0
kind load docker-image three-tier-backend:1.0
```

The manifests use `imagePullPolicy: IfNotPresent`, so the local images are used.

## 2. Create namespace and credentials

```bash
kubectl apply -f k8s/00-namespace.yaml
kubectl -n three-tier create secret generic db-credentials \
  --from-literal=POSTGRES_DB=appdb \
  --from-literal=POSTGRES_USER=appuser \
  --from-literal=POSTGRES_PASSWORD='change-this-local-password'
```

Secrets are deliberately created imperatively so credentials do not need to be
committed to Git. Kubernetes Secret values are base64-encoded, not encrypted by
base64. For production, enable encryption at rest, restrict RBAC, and use an
external secret manager or sealed/external secrets workflow.

## 3. Deploy the database, API, and frontend

```bash
kubectl apply -f k8s/10-configmap.yaml
kubectl apply -f k8s/20-postgres.yaml
kubectl apply -f k8s/30-backend.yaml
kubectl apply -f k8s/40-frontend.yaml
kubectl -n three-tier rollout status deployment/postgres
kubectl -n three-tier rollout status deployment/backend
kubectl -n three-tier rollout status deployment/frontend
kubectl -n three-tier get pods,svc,pvc
```

Open the app:
```bash
kubectl -n three-tier port-forward service/frontend 8080:80
```
Visit http://localhost:8080. Click **Refresh visit count**. The count should
increase because the API writes to PostgreSQL.

## 4. Explore configuration

The backend reads non-sensitive settings from `app-config`:
- `APP_ENV`
- `LOG_LEVEL`
- `GREETING`

It reads credentials from `db-credentials` Secret:
- `POSTGRES_DB`
- `POSTGRES_USER`
- `POSTGRES_PASSWORD`

Inspect keys (avoid printing secret values in shared terminals):
```bash
kubectl -n three-tier describe configmap app-config
kubectl -n three-tier get secret db-credentials
```

Change a ConfigMap value:
```bash
kubectl -n three-tier patch configmap app-config \
  --type merge -p '{"data":{"GREETING":"Hello from the updated ConfigMap"}}'
```

Because these values are injected as environment variables, existing containers
do not see the update. Restart the backend Deployment:
```bash
kubectl -n three-tier rollout restart deployment/backend
kubectl -n three-tier rollout status deployment/backend
```
Refresh the browser. The new greeting should appear. Kubernetes does not
automatically restart Pods when a ConfigMap or Secret used as environment
variables changes.

Note: ConfigMap values mounted as files are updated eventually by kubelet
(projection delay applies), but the application must re-read/reload the file.
A `subPath` mount does not receive automatic updates.

## 5. Hands-on labs

### Lab A — Inspect the resources
```bash
kubectl -n three-tier get deploy,rs,pods,svc,cm,secrets,pvc
kubectl -n three-tier describe deployment backend
kubectl -n three-tier get endpoints
```
Expected: three Deployments, three Services, a ConfigMap, a Secret, and a PVC.
The backend and frontend Services should have ready endpoints.

### Lab B — Prove Service discovery
```bash
kubectl -n three-tier run dns-test --rm -it --restart=Never \
  --image=busybox:1.36 -- nslookup backend
```
Expected: DNS resolves `backend` to the backend Service ClusterIP.

### Lab C — Break and recover the API
```bash
kubectl -n three-tier scale deployment/backend --replicas=0
kubectl -n three-tier get pods
kubectl -n three-tier scale deployment/backend --replicas=1
kubectl -n three-tier rollout status deployment/backend
```
Expected: API requests fail while scaled to zero and recover after the Pod is ready.

### Lab D — Observe self-healing
```bash
POD=$(kubectl -n three-tier get pod -l app=backend -o jsonpath='{.items[0].metadata.name}')
kubectl -n three-tier delete pod "$POD"
kubectl -n three-tier get pods -w
```
Expected: Deployment creates a replacement Pod.

### Lab E — Persistence
1. Add a few visits through the web page.
2. Delete the PostgreSQL Pod:
```bash
kubectl -n three-tier delete pod -l app=postgres
kubectl -n three-tier rollout status deployment/postgres
```
3. Refresh the page. The visit count should remain because data is on the PVC.

### Lab F — Configuration update
Follow section 4. Record the greeting before and after restart. Explain why the
ConfigMap patch alone did not change the environment variable inside the running Pod.

## 6. Troubleshooting

| Symptom | Checks / likely fix |
|---|---|
| `ImagePullBackOff` | Confirm image names/tags; load local images into Minikube/kind. |
| Backend not Ready | `kubectl logs deploy/backend`; check DB Secret keys and Postgres readiness. |
| DB connection refused | `kubectl get endpoints postgres`; inspect `kubectl logs deploy/postgres`. |
| Frontend shows API error | Check backend endpoints and `kubectl logs deploy/frontend`. |
| PVC Pending | Check `kubectl get storageclass`; enable the cluster's default dynamic provisioner. |
| Config change not visible | Env vars are fixed at container start; restart the Deployment. |
| Pod stuck Pending | `kubectl describe pod <pod>`; inspect events, resources, and PVC binding. |

Useful commands:
```bash
kubectl -n three-tier get events --sort-by=.lastTimestamp
kubectl -n three-tier logs deployment/backend
kubectl -n three-tier logs deployment/postgres
kubectl -n three-tier describe pod <pod-name>
```

## 7. Clean up

```bash
kubectl delete namespace three-tier
```

This removes the namespace resources, including the PVC. Whether the underlying
volume is deleted depends on the StorageClass reclaim policy.

## Production hardening checklist

- Use TLS at ingress and network policies to restrict traffic.
- Use a managed database or production-grade PostgreSQL setup with backups,
  restore tests, monitoring, and deliberate storage sizing.
- Enable encryption at rest for Secrets; use least-privilege RBAC.
- Store credentials in a secret manager; rotate them.
- Pin images by immutable digest and scan them.
- Add resource requests/limits, PodDisruptionBudgets, and autoscaling as needed.
- Use a migration job rather than relying on app startup for schema changes.
- Add ConfigMap checksum annotations or a deployment automation mechanism to
  trigger rollouts when configuration changes.
