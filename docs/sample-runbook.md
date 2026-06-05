# High Memory Usage Runbook

**Service:** All production services  
**Severity:** P2 (escalate to P1 if OOM kills are occurring)  
**Owner:** Platform SRE

---

## Overview

This runbook covers the response procedure for high memory usage alerts. The alert fires when
container memory utilization exceeds 85% of the request limit for more than 5 minutes.

---

## Symptoms

- `MemoryUtilizationHigh` alert in PagerDuty
- OOM kill events in `kubectl describe pod` output (`Reason: OOMKilled`)
- Increased GC pause times in JVM services
- API latency degradation (secondary effect of memory pressure)

---

## Immediate Triage

### 1. Check which pods are affected

```bash
kubectl top pods -n <namespace> --sort-by=memory
kubectl get events -n <namespace> | grep -i oom
```

### 2. Check if it's a spike or a trend

Pull memory usage from Grafana over the last 24h. A spike suggests a traffic surge or a
bad deployment. A slow upward trend suggests a memory leak.

For a quick Prometheus query:
```
container_memory_working_set_bytes{namespace="prod", container!="POD"} / container_spec_memory_limit_bytes
```

### 3. Check recent deployments

```bash
kubectl rollout history deployment/<name> -n <namespace>
```

If high memory started after a recent rollout, a rollback is the fastest mitigation.

---

## Mitigation Options

### Option A: Increase memory limit (short-term)

Only do this if you're confident it's a transient spike and the service is otherwise healthy.
This buys time without fixing root cause.

```bash
kubectl set resources deployment/<name> \
  --limits=memory=2Gi \
  --requests=memory=1Gi \
  -n <namespace>
```

### Option B: Roll back the deployment

If the spike correlates with a recent deploy:

```bash
kubectl rollout undo deployment/<name> -n <namespace>
kubectl rollout status deployment/<name> -n <namespace>
```

### Option C: Horizontal scale-out

If the issue is load-related (memory scales with request volume):

```bash
kubectl scale deployment/<name> --replicas=<current+2> -n <namespace>
```

Or adjust the HPA temporarily:
```bash
kubectl patch hpa <name> -n <namespace> -p '{"spec":{"maxReplicas":20}}'
```

---

## Root Cause Investigation (post-mitigation)

Once the immediate alert is resolved:

1. **Profile the service** — for JVM services, take a heap dump:
   ```bash
   kubectl exec -it <pod> -- jcmd 1 GC.heap_info
   kubectl exec -it <pod> -- jmap -histo 1 | head -30
   ```

2. **Check for connection pool leaks** — look for growing counts of open DB/Redis connections

3. **Review recent code changes** — look for unbounded caches, large object allocations, or
   missing pagination on data queries

4. **Check external dependencies** — slow downstream services can cause request queuing,
   which inflates in-flight object counts

---

## Escalation

If OOM kills are continuous and rollback hasn't resolved it within 15 minutes, page the
on-call developer for the affected service. Include:
- Screenshot of Grafana memory graph (last 2h)
- Output of `kubectl describe pod <affected-pod>`
- Recent deploy history

---

## Prevention

- All new services must set memory requests and limits in their Helm chart (CI enforces this)
- Memory leak detection via Grafana alert: `MemoryGrowthRate > 10% per hour sustained 2h`
- Load test environments should mirror production memory limits
