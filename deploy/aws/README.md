# deploy/aws

Single-instance reference deployment. Full guide: [`../../docs/aws-deployment.md`](../../docs/aws-deployment.md).

| File | Purpose |
|---|---|
| `cloudformation/kerux-ec2.yaml` | The stack: Secrets Manager secrets, S3 backup bucket, IAM role (least privilege), zero-ingress security group, launch template (IMDSv2, encrypted gp3), EC2 instance with creation signal, CloudWatch log group, heartbeat + recovery alarms, optional SNS email |
| `userdata/bootstrap.sh` | Host bootstrap fetched by user-data at the pinned Kerux version: packages → `kerux` service user → Hermes install → secrets → profile → model provider → systemd service + timers → CloudWatch agent |

Deploy (CLI):

```bash
aws cloudformation deploy \
  --stack-name kerux \
  --template-file deploy/aws/cloudformation/kerux-ec2.yaml \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides VpcId=vpc-… SubnetId=subnet-… SlackAllowedUsers=U0123ABCD AlertEmail=you@example.com
# then fill the Slack secret out-of-band (or pass SlackBotToken/SlackAppToken as NoEcho parameters):
aws secretsmanager put-secret-value --secret-id kerux/kerux/slack \
  --secret-string '{"SLACK_BOT_TOKEN":"xoxb-…","SLACK_APP_TOKEN":"xapp-…","SLACK_ALLOWED_USERS":"U0123ABCD"}'
aws ssm start-session --target <InstanceId>
sudo -u kerux kerux secrets sync --prefix kerux/kerux --region us-east-1 && sudo kerux restart
```

Lint locally: `cfn-lint deploy/aws/cloudformation/kerux-ec2.yaml` and `shellcheck deploy/aws/userdata/bootstrap.sh`
(both run in `scripts/lint.sh`).
