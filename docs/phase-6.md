# Phase 6 release guide

This deployment is a private synthetic demonstration. The release uses its own PostgreSQL 17 volume, a one-shot migration and seed job, a non-root FastAPI process with a background worker thread and a non-root Next.js server. Only the web service publishes a port, on loopback. Provider keys are absent from the release. No external messages or payments are needed.

## Current local acceptance

See [the follow-up audit](acceptance-recheck.md) for the latest evidence. The original checks below record the earlier release.

To use local inference on a new machine, run the model installer from the project root and add LOCAL_AI=1 to the private .release.env file before starting Compose. Leave it unset to use lexical search without the weights. The installer downloads about 542 MB into data/local/models and verifies the ONNX file digests. Models mount read-only and are excluded from source packages. Allow additional startup time for model loading.

```powershell
rtk proxy uv run --frozen python -m scripts.fetch_models
rtk proxy uv run --frozen python -m scripts.evaluate_local
rtk proxy uv run --frozen --with playwright==1.66.0 python -m playwright install chromium
rtk proxy uv run --frozen --with playwright==1.66.0 python -m scripts.browser_check
```

The browser check uses local demo accounts without printing passwords. The optional SMOKE_WRITES=1 scenario requires a newly seeded disposable Compose project whose name starts with tracedot-qa. It changes case 0482 in that project. CI creates that project separately from the development database.

## Original local checks

All 44 Python tests passed, along with PGlite and PostgreSQL schema tests, lint, formatting, TypeScript, Docker builds and local CloudFormation lint. GitHub Actions has not run remotely. The AWS stack was not provisioned.

The release served the queue with ten open SSE subscriptions against an eight-connection pool. The proxy delivered keepalives with normal compression negotiation after the API marked SSE responses no-transform. In a separate 40-request queue sample with concurrency four, median and p95 were 60.1 and 98.8 ms before the outage and 75.0 and 115.9 ms after recovery. These measurements include the local web proxy and use four seeded reviewer cases. The database interruption produced HTTP 503 while the synthetic preview remained reachable. Sign-in, investigation, logout and stream checks passed again after reconnect. A separate restore matched the three aggregate checks.

The backend suite covers tenant isolation, cookie sessions, CSRF, authorization, replay, conflicting edits, approval, provider failure, recovery and read-only AI output. The connector tests substitute local responses. The UI smoke script checks HTTP responses and the API proxy, without driving a browser. The final blueprint hover animation still needs a visual check.

The offline evaluation used 40 synthetic English messages in four stratified folds. The logistic classifier scored 0.6698 macro-F1 and the keyword baseline scored 0.7196. Keep human approval and review in place. Retrieval ranked the expected policy first on 12 of 12 synthetic queries. The regression thresholds of 0.66 macro-F1 and 12 of 12 top results detect changes against these examples only. Citation validation checks source membership, not factual entailment. Live hosted model quality remains unmeasured.

The local security review covered access boundaries, response headers, sanitized API error reporting, dependency audits and separation of demo secrets. The release exposes HTTP only through loopback. A public deployment would need an HTTPS ingress, secure cookie configuration and a separate origin review. The API sees the proxy as the client, so the IP rate limit is shared. Both dependency audits reported no known vulnerabilities at the time of the check.

The rollback rehearsal injected a smoke failure and restored the saved image pair, then repeated the checks. Both tags referred to the same build. Real version-to-version downgrade compatibility requires a previous release.

## Reproduce the release

Run in RefundTrace with Docker Compose v2, BuildKit, uv and Python 3.13. The generated .release.env is separate from the developer .env. Keep it and the accounts and runtime volumes private. Run the credential creation command once on a fresh install.

```powershell
rtk proxy python -c "import secrets;open('.release.env','x',encoding='ascii').write('RELEASE_DB_PASSWORD='+secrets.token_hex(32)+'\n')"
rtk proxy uv sync --locked
rtk proxy docker compose --env-file .release.env -f compose.release.yaml build api web
rtk proxy docker compose --env-file .release.env -f compose.release.yaml up --no-build -d --wait
rtk proxy uv run --frozen python -m scripts.release_check
```

Open [the isolated release](http://127.0.0.1:3310/). Use the exact IP address because the API checks the browser origin. An administrator can privately retrieve the generated demo accounts using the migration container. Avoid recording its output.

```powershell
rtk proxy docker compose --env-file .release.env -f compose.release.yaml run --rm --no-deps migrate cat /app/accounts/accounts.txt
```

## Monitoring and recovery

Use the following commands to view container health and correlate a browser response's X-Request-ID with a route template, duration in milliseconds, HTTP status and error class. Health probes check the proxy path, database access and worker thread. The API logs omit cookies, request bodies and query strings. Duration measures time to response headers. A stream can disconnect later. Docker rotates the logs. An unhealthy container needs investigation even if it is still running.

```powershell
rtk proxy docker compose --env-file .release.env -f compose.release.yaml ps -a
rtk proxy docker compose --env-file .release.env -f compose.release.yaml logs --tail=100 api web
```

On an idle isolated stack, run the drill below. It dumps the database into memory and restores into a uniquely named disposable database in the same cluster, compares case totals, revision sums and audit counts, then drops only that copy. It stops the release DB, checks 503 handling and public preview availability, restarts the DB in a finally block and repeats the signed-in checks. It does not simulate losing the entire host. For host loss, retain encrypted off-host copies of the database, runtime and accounts volumes and the release password together.

```powershell
rtk proxy uv run --frozen python -m scripts.release_check --drill
```

For subsequent upgrades use a new image tag. The rollout saves the previous running image IDs as rollback tags and restores those images on a failed health check or smoke test. Keep migrations backward compatible. Image rollback does not undo SQL changes. After a rollback, keep the previous version selected before running Compose again.

```powershell
$env:RELEASE_TAG = 'candidate-2'
rtk proxy docker compose --env-file .release.env -f compose.release.yaml build api web
rtk proxy uv run --frozen python -m scripts.rollout candidate-2
```

Use Docker Compose down without volume removal to stop this demo. Keep the same tag and release password for the next start.

## CI and AWS

The GitHub Actions workflow at the Git root uses the RefundTrace subdirectory. It checks dependencies, lint, formatting, TypeScript, the schema against two databases, Python integration tests, offline AI regressions and CloudFormation. It deploys to an ephemeral runner, performs the recovery drill and packages a source archive, template and evaluation report. It requires no AWS credentials.

Create an archive locally with the following command.

```powershell
rtk proxy uv run --frozen python -m scripts.package_demo
rtk proxy uvx cfn-lint infra/demo.yaml
```

For a future authorized AWS demo, place the resulting archive in a private S3 bucket under releases/<digest>.tar.gz in the target region. Use SSE-S3 encryption. Supply the bucket, SHA-256 digest, VPC, private subnet with NAT and a Canonical Ubuntu Server 24.04 amd64 AMI with SSM Agent to the [CloudFormation template](../infra/demo.yaml). The stack requires CAPABILITY_IAM. Its instance has no public IP or inbound rule. Bootstrap verifies the digest and builds the application. Check cloud-init status and the Docker health checks through Session Manager before accepting the deployment. Forward instance port 3310 to local port 3310 using AWS-StartPortForwardingSession, then open the loopback URL. For a new digest use a fresh stack and verify it before retiring the old one. User data runs on initial boot. Deleting the stack deletes the instance disk and its local data.

The template defines a CloudWatch host status alarm. Set AlarmTopic to an existing SNS topic ARN for alarm and recovery notifications. Delivery verification, a public endpoint, multi-host failover and managed backups are outside this private demo. No cloud resources are needed for the local drill.
