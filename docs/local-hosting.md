# Local hosting: your disk, your machine, no cloud

Kerux does not need AWS. Three ways to run it on hardware you own, all with the same install, profile, connectors
and automations. Slack connectivity is Socket Mode (outbound only), so none of them opens a port.

| Option | What it is | Best for | Trade-offs |
|---|---|---|---|
| **A · Laptop / desktop, internal disk** | `install.sh` + `kerux init`; gateway as a launchd/systemd *user* service | Trying Kerux, a one-person bot | Offline while the machine sleeps (Socket Mode reconnects on wake) |
| **B · Portable encrypted SSD** | `kerux init --data-dir /Volumes/Kerux/hermes` — config, tokens, sessions, memory, skills, automations and backups all live on the SSD; the bot identity follows the drive | "I want it on a disk I control", moving between machines | One machine at a time (one Slack bot token = one running gateway); APFS-encrypted or ext4-on-LUKS only; stop before ejecting (the watchdog enforces it) |
| **C · Always-on home box** | Mini PC / NUC / Raspberry Pi 5 / spare machine running Linux; `deploy/local/bootstrap.sh` sets up a service user, system service, watchdog and nightly backup | "No AWS, but always on" | You own patching and power; put the box on a UPS; use Tailscale for admin access (`docs/network-tailscale.md`) |

Not recommended: Docker Compose on a NAS (different runtime from the EC2 path; later) and AWS emulators
(LocalStack): they add a fake cloud to maintain and buy no security — the secrets sit on the same disk anyway.

---

## Option B — portable encrypted SSD

### Prepare the disk once

- **macOS:** Disk Utility → Erase → *APFS (Encrypted)*, GUID map, a strong passphrase; name it e.g. `Kerux`.
  After the first mount: Finder → Get Info on the volume → **untick "Ignore ownership on this volume"**
  (otherwise every local account can read the files; `kerux` warns about this).
- **Linux:** `cryptsetup luksFormat /dev/sdX && cryptsetup open /dev/sdX kerux && mkfs.ext4 /dev/mapper/kerux`,
  mount it at `/media/$USER/Kerux` (or an `/etc/fstab` entry with `nofail`).
- **Never** exFAT, FAT32 or NTFS: they ignore `chmod 0600` and break SQLite locking. `kerux` refuses them.

### Install

```bash
curl -fsSL https://raw.githubusercontent.com/fzmhd1/kerux/main/install.sh | bash
export PATH="$HOME/.local/bin:$PATH"
kerux init --data-dir /Volumes/Kerux/hermes        # Linux: /media/$USER/Kerux/hermes
```

`--data-dir` runs the filesystem checks (below), records the volume's identity in `~/.kerux/data-dir.json`,
then continues with the normal `init` (Slack app created for you, profile, model, service). Afterwards:

```bash
echo 'eval "$(kerux shellenv)"' >> ~/.zshrc     # engine commands in your shell use the SSD home
kerux service install                          # the service pins HERMES_HOME to the SSD (launchd plist / systemd unit)
kerux watchdog install                          # stops the gateway if the disk disappears, restarts it when it is back
kerux backup install --to /Volumes/OtherDisk/kerux-backups   # nightly copy somewhere that is not the SSD
```

`kerux` finds the data dir on its own (`~/.kerux/data-dir`); `HERMES_HOME` in your environment overrides it.

### Filesystem checks (`kerux data-dir set`, `kerux doctor`)

| Probe | Why | Result |
|---|---|---|
| filesystem type | exFAT/FAT/NTFS have no POSIX permissions; SMB/NFS break SQLite locking | FAIL (refuse) |
| `chmod 0600` sticks | `.env` holds Slack tokens | FAIL |
| `fcntl` lock + SQLite WAL round-trip | sessions and schedules live in SQLite | FAIL |
| execute a script from the dir | the per-machine engine runtime (venv) lives in the home; `noexec` mounts break it | FAIL |
| free space | runtime + sessions + backups | FAIL < 3 GiB, WARN < 10 GiB |
| `noowners` mount flag (macOS "Ignore ownership") | files readable by any local account | WARN |
| encryption (APFS/FileVault or dm-crypt) | portable disk, clear-text tokens | WARN when not encrypted |
| removable volume | reminder: stop before unplugging | INFO |

Override a FAIL with `--force` only when you understand why it fired.

### Moving the drive to another machine

1. On the old machine: `kerux stop` (or just let the watchdog stop it when you unplug — but stopping
   first avoids a half-written SQLite page), eject.
2. On the new machine: install Kerux the same way, plug the drive in, `kerux data-dir set /Volumes/Kerux/hermes`
   (re-records the identity for this machine), `kerux service install`, `kerux watchdog install`.
   The first start prepares a per-machine runtime inside the home (~4–5 minutes). Tokens, memory, sessions,
   automations and connectors come along unchanged.
3. Never run two gateways from one Slack app: Slack delivers each Socket Mode event to one connection, and two
   bots with the same token behave unpredictably. One drive, one running machine.

### Migrating an existing laptop install onto the SSD

```bash
kerux data-dir set /Volumes/Kerux/hermes
kerux data-dir migrate                 # hermes backup of ~/.hermes → kerux restore into the SSD home
kerux service install --force         # re-pin the service to the new home
```

The old home is left in place until you delete it.

### What the watchdog does (`kerux watchdog`)

Every 2 minutes (`--interval`), from launchd or a systemd timer:

| State | Trigger | Action | Notification (only on change) |
|---|---|---|---|
| `data-disk-missing` | the data dir is gone or its mount point is not mounted | **stop the gateway** via launchd/systemd (never through the engine, which must not touch the missing path) | desktop + Slack DM to the first allow-listed user |
| `data-disk-foreign` | a different volume is mounted where the data disk was | stop the gateway; refuse to start | same |
| `low-disk` | < 1 GiB free on the data dir | none | same |
| `down` → `recovered` | gateway not running | start it; report `recovered` or `down` | same |
| `ok` | gateway running, disk present | none | one "back" message after an incident |

State: `~/.kerux/watchdog.json` · log: `~/.kerux/watchdog.log` (rotated at 1 MB) · `kerux watchdog status`.
Slack DMs use the bot token directly (the bot itself is down), so the watchdog still reaches you; `--no-slack`
disables that. Set `KERUX_WATCHDOG_NO_ACTION=1` to run a check that only reports.

On Linux home boxes the gateway unit is additionally bound to the data disk's mount unit
(`RequiresMountsFor` + `BindsTo`), so systemd itself stops the gateway the moment the disk goes away.

---

## Option C — always-on home box (Linux)

Any x86-64 or arm64 Linux with systemd: Debian/Ubuntu, Raspberry Pi OS (64-bit), Fedora, Arch.

```bash
git clone https://github.com/fzmhd1/kerux /tmp/kerux
sudo KERUX_DATA_DIR=/srv/kerux/hermes KERUX_BACKUP_DIR=/mnt/backup/kerux \
     KERUX_SLACK_TOKENS=/tmp/tokens.json bash /tmp/kerux/deploy/local/bootstrap.sh
```

What it does (idempotent, logs to `/var/log/kerux-bootstrap.log`):

1. Installs OS packages (`git curl tar gzip jq libatomic python3`), creates the `kerux` service user with linger.
2. Clones Kerux to `/opt/kerux`, links `/usr/local/bin/kerux`.
3. `KERUX_DATA_DIR` (optional): runs the filesystem checks as `kerux` and records the data dir.
4. Installs the engine as `kerux` (non-interactive, browser tools skipped), applies the Kerux profile.
5. Imports Slack tokens from `KERUX_SLACK_TOKENS` — the `tokens.json` you produced on your laptop with
   `kerux slack-bootstrap --out tokens.json` — then shreds the file. (Home boxes rarely have a browser; this
   keeps the two-click install while the callback happens on your laptop.)
6. `kerux service install --system --run-as-user kerux` with the resource drop-in (`MemoryMax`, `TasksMax`,
   `Restart=always`, `NoNewPrivileges`) and, with a data dir, the mount-unit binding.
7. `kerux watchdog install --system` (2-minute timer) and, with `KERUX_BACKUP_DIR`, a nightly
   `kerux backup install --to … --system` (03:15 by default, `KERUX_BACKUP_AT`).
8. Prints the remaining human steps: model provider (`kerux model` as the service user), first `kerux doctor`.

Operations: `kerux status`, `kerux logs -f`, `systemctl list-timers 'kerux-*'`,
`sudo -u kerux -H env HERMES_HOME=/srv/kerux/hermes kerux doctor`. Admin access from elsewhere: Tailscale SSH
(design in `docs/network-tailscale.md`) — do not expose SSH to the internet for this.

### Mac mini as the home box

Same as option A/B on macOS, but: the gateway is a LaunchAgent, so the user must be logged in — enable automatic
login for the service account, disable sleep (System Settings → Energy → *Prevent automatic sleeping*), and run
`kerux watchdog install`. A LaunchDaemon variant (runs without login) is planned.

---

## Backups

`kerux backup [dest]` runs the engine's backup, **verifies the archive** (`zipfile -t`), keeps the last 7 local copies
in `<data dir>/backups/`, and optionally copies to:

- a local directory on *another* disk or a mounted NAS share (`/Volumes/OtherDisk/kerux-backups`,
  `/mnt/nas/kerux`) — the copy is verified too and the last 14 are kept; Kerux warns when the destination is on
  the same disk as the data dir;
- `s3://bucket/prefix` (needs the AWS CLI and credentials).

`kerux backup install --to <dest> [--at HH:MM] [--system]` schedules it daily (launchd or systemd).
`kerux backup list` shows local archives; `kerux watchdog status` shows the last successful run.

Restore anywhere: install Kerux, then `kerux restore <zip>` into the target home (`--keep-host` keeps that
machine's provider/model choices). Backups contain tokens — store them like secrets.

## Security notes for local hosting

- Encrypt the disk (APFS Encrypted / FileVault / LUKS). The `.env` is `0600`, but a stolen unencrypted drive
  makes that irrelevant.
- The bot has whatever network access the machine has. Prefer read-only connector credentials; put the machine
  on a Tailscale tailnet with a deny-by-default ACL rather than on a flat home LAN with the NAS.
- Keep one running gateway per Slack app. Use `kerux doctor` after every move.
- Physical access = access: a home box should sit where guests do not.
