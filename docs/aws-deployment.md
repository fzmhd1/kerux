# AWS deployment

One CloudFormation stack provisions a single hardened EC2 instance that runs Kerux. Status: template and
bootstrap scaffolded and lint-clean; **first live test deploy is Phase 3** (see `docs/PLAN.md`).

## What the stack creates

| Resource | Purpose | Hardening |
|---|---|---|
| EC2 instance (`t4g.medium`, AL2023 arm64) via launch template | Runs Hermes + Kerux | IMDSv2 required, encrypted gp3 root, no key pair, no inbound SG rules |
| Security group | Egress only | TCP 443 anywhere + UDP 123 to Amazon Time Sync; **no ingress** |
| IAM role + instance profile | Least privilege | SSM core, CloudWatch agent, read own secrets, write backups, `cloudwatch:PutMetricData` (namespace `Kerux`), Bedrock invoke/list when selected |
| Secrets Manager `kerux/<stack>/slack`, `/provider` (+ `/connectors/*` you create) | Source of truth for tokens | Rendered to `~/.hermes/.env` (0600) by `kerux secrets sync` |
| S3 backup bucket | Nightly `hermes backup` zips | Versioned, SSE-S3, public access blocked, TLS-only policy, lifecycle expiry, **retained on stack delete** |
| CloudWatch log group `/kerux/<stack>` | Bootstrap + Hermes logs | Retention parameter |
| Alarms | `Kerux/GatewayHeartbeat` < 1 for 10 min (missing = breaching); EC2 system-status → auto-recover | Optional SNS email |

Admin access is **SSM Session Manager only**: `aws ssm start-session --target <InstanceId>` (output `SsmSession`).

## Deploy

Console: upload `deploy/aws/cloudformation/kerux-ec2.yaml`, fill VPC/subnet, member IDs, tokens (or leave blank),
provider. CLI:

```bash
aws cloudformation deploy --stack-name kerux \
  --template-file deploy/aws/cloudformation/kerux-ec2.yaml \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides VpcId=vpc-0123 SubnetId=subnet-0123 \
      SlackAllowedUsers=U0123ABCD AlertEmail=ops@example.com \
      ModelProvider=bedrock BedrockModelId=us.anthropic.claude-sonnet-4-6 KeruxVersion=main
```

### Supplying Slack tokens

- **In the stack (NoEcho parameters):** simplest. Note CloudFormation stores NoEcho parameter values (masked
  in the console/API); the secret itself is the operational copy.
- **Out-of-band (recommended for strict environments):** leave the token parameters blank, then
  `aws secretsmanager put-secret-value --secret-id kerux/<stack>/slack --secret-string '{"SLACK_BOT_TOKEN":"…","SLACK_APP_TOKEN":"…","SLACK_ALLOWED_USERS":"U…"}'`
  and on the host `sudo -u kerux kerux secrets sync --prefix kerux/<stack> --region <r> && sudo kerux restart`.
  Until then the heartbeat alarm stays in ALARM — by design.

### Connector secrets on AWS

Create one secret per connector, named `kerux/<stack>/connectors/<name>`, holding a flat JSON of the connector's
`KERUX_*` keys (see each `connectors/<name>/connector.yaml`). `kerux secrets sync` merges them into `.env`; then
`sudo -u kerux kerux connect <name>` renders the `mcp_servers` entry (it skips prompts for keys already present).

## Bootstrap sequence (user-data → `bootstrap.sh`)

packages → `kerux` service user → clone Kerux at `KeruxVersion` into `/opt/kerux` → Hermes installer as `kerux`
(non-interactive, browser tools skipped) → `kerux secrets sync` → `kerux apply-profile` → model provider
(Bedrock extra + `model.provider: bedrock`) → `kerux service install --system --run-as-user kerux` + systemd
drop-in (`MemoryMax=3G`, `TasksMax=512`, `Restart=always`) → heartbeat/backup timers → CloudWatch agent →
`cfn-signal`. Log: `/var/log/kerux-bootstrap.log` (also in CloudWatch). Re-run with `sudo /usr/local/sbin/kerux-bootstrap`.

## Costs (estimate, us-east-1, on-demand)

t4g.medium ≈ $24/mo · 30 GiB gp3 ≈ $2.40 · 2 secrets ≈ $0.80 · CloudWatch logs/alarms/S3 ≈ $1–3. Model usage is
billed by the provider (Bedrock on the same bill). Rough total **$30–35/month** before model tokens.

## Upgrade, backup, teardown

- Upgrade: `sudo -u kerux kerux upgrade` (backs up, `kerux upgrade`, re-applies profile), then restart the unit.
  To move Kerux itself, update `KeruxVersion` and re-run the bootstrap or update the stack.
- Backup: nightly timer → `s3://<BackupBucket>/backups/`. Manual: `sudo -u kerux kerux backup s3://<bucket>/backups`.
- Restore onto a fresh stack: copy the zip to the host, `sudo -u kerux kerux restore <zip> --keep-host`, restart.
- Teardown: delete the stack. The backup bucket is retained (empty and delete it yourself); the Slack app is
  deleted at https://api.slack.com/apps.

## Not yet verified (Phase 3)

Installer behaviour on AL2023 arm64 as a service user; the generated system unit name/`User=`; Hermes exact-version
pinning; `model.provider` key values for non-Bedrock providers; `aws-cfn-bootstrap` availability on the AMI.
