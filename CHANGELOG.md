# Changelog

All notable changes to Kerux are documented here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning: [SemVer](https://semver.org/).

## [Unreleased]

### Added
- Repository scaffold, Apache-2.0 license, implementation plan (`docs/PLAN.md`).
- `install.sh` and `bin/kerux` CLI skeleton (init, apply-profile, connect, doctor, status, backup, upgrade, secrets, heartbeat).
- Hardened Hermes profile (`profile/`), connector catalog schema and five draft connector recipes.
- CloudFormation template and EC2 bootstrap for a single-instance deployment (`deploy/aws/`).
