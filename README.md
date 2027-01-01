<p align="center"><strong>English</strong>　·　<a href="README-fa.md">فارسی</a>　·　<a href="https://github.com/MohmRzw/FileDrop/releases/latest">Latest release</a>　·　<a href="CHANGELOG.md">Changelog</a></p>

<a href="screens/en/cover.png"><img src="screens/en/cover.png" width="100%" alt="FileDrop · Temporary file sharing on your own server"></a>

<p align="center" dir="ltr"><a href="#setup">Install</a>　·　<a href="#share">First link</a>　·　<a href="#storage">Storage</a>　·　<a href="#console">Server menu</a>　·　<a href="#upgrade">Upgrade</a>　·　<a href="#help">Troubleshooting</a>　·　<a href="#demo">Local demo</a></p>

**FileDrop** turns a file or a text note into a temporary link or QR code. Choose when it expires, limit downloads and pause access from your dashboard. Files stay on your server.

<table>
<tr><th width="50%">Send a file</th><th width="50%">Admin dashboard</th></tr>
<tr><td width="50%"><a href="screens/en/upload.png"><img src="screens/en/upload.png" width="100%" alt="Send a file"></a></td><td width="50%"><a href="screens/en/dashboard.png"><img src="screens/en/dashboard.png" width="100%" alt="Admin dashboard"></a></td></tr>
</table>

*Select a screenshot to view it at full size. All examples use local demo data.*

<a name="setup"></a>

## Install on a server

Tested on **Ubuntu 22.04, 24.04 and 26.04** and **Debian 12 and 13** on both **AMD64** and **ARM64**. Use an interactive SSH session with Bash, curl, systemd and root or sudo access.

| Before you start | What to check |
|---|---|
| Address | Use a public IPv4 or point your domain to this server. |
| TCP 80 | Keep this port free and publicly reachable for certificate issuance and renewal, even on a custom HTTPS port. |
| TCP 443 | Default HTTPS port. You can choose another free port and allow it through the firewall. |

Review the [bootstrap](get.sh) and [installer](install.sh). Setup can install missing packages through APT with your permission. Docker may change firewall rules and publishes the HTTPS port on all interfaces.

```bash
curl -fsSL https://raw.githubusercontent.com/esodrevo/FileDrop/main/install.sh -o /tmp/fd-install.sh && sudo bash /tmp/fd-install.sh && rm -f /tmp/fd-install.sh
```

1. Set **different passwords** for administration and uploads. Press Enter at either prompt to generate 12 random characters, or enter and confirm at least 12 characters. Stop screen sharing before revealing generated passwords.
2. Enter your IPv4 or domain without a URL scheme. Press Enter for port 443.
3. Open the printed HTTPS address. Use `/` for uploads and `/admin` for management. Include the port if you changed it.

**Private by default.** Keep the upload password for trusted senders. Recipients only need the share link and any file password you set. Enable two-step verification for the administrator. FileDrop does not scan uploads for malware. Read the [security guide](SECURITY.md).

<a name="share"></a>

## Create a one-time link

1. Drop a file into the upload area and choose a lifetime, for example **1 day**.
2. Set **Downloads per file** to **1**. If you set a download password, send it separately.
3. Choose **Create link** and share the link or QR code. Testing the real link can use up the download. Try a sample file first.

<table>
<tr><th width="50%">Set a download limit</th><th width="50%">Copy the link or save the QR code</th></tr>
<tr><td width="50%"><a href="screens/en/queue.png"><img src="screens/en/queue.png" width="100%" alt="Set a download limit"></a></td><td width="50%"><a href="screens/en/share.png"><img src="screens/en/share.png" width="100%" alt="Copy the link or save the QR code"></a></td></tr>
</table>

**Share plain text.** For a note or a UTF-8 `.txt` file up to 2 MiB, enable direct viewing. The link opens as plain text. Expiry, password and access limits still apply. A messaging app that previews the link may consume a one-time view.

<a name="storage"></a>

## Manage files and storage

<table>
<tr><th width="50%">Find and manage links</th><th width="50%">Uploads and transfers</th></tr>
<tr><td width="50%"><a href="screens/en/files.png"><img src="screens/en/files.png" width="100%" alt="Find and manage links"></a></td><td width="50%"><a href="screens/en/limits.png"><img src="screens/en/limits.png" width="100%" alt="Uploads and transfers"></a></td></tr>
</table>

In **Files**, search by name to inspect download counts, pause a link or delete a file. In **Settings → Uploads and transfers**, adjust these limits separately.

| Setting | How it works |
|---|---|
| Storage | Use all available space, a percentage of the volume or a fixed quota. Existing limits survive upgrades. |
| File size | Set a per-file ceiling or use the available capacity. A 20 GiB limit does not reserve 20 GiB. |
| System reserve | Automatic mode targets 2% up to 2 GiB. A minimum reserve still applies. Other apps can consume free space. |
| Transfers | Tune chunk size, parallelism and retries. Keep chunks below any proxy request limit. |

**Interrupted upload?** With chunking enabled, reopen FileDrop in the same browser profile and select the original file again. The original sharing rules still apply.

<a name="console"></a>

## Server menu

Run the command over SSH. Enter a number and press Enter. Use 0 to go back or exit.

```bash
sudo filedrop
```

| Options | Actions in order |
|---|---|
| 1 · 2 | Change address or port · Reset passwords |
| 3 · 4 · 5 | Show status and links · Restart · Check certificate renewal |
| 6 · 7 · 8 | Start · Stop · View logs |
| 9 · 10 · 11 · 12 | Back up · Restore data · Check disk usage · Disable two-step login |
| 13 · 14 · 15 | Check for updates · Install the latest compatible update · Select a version |
| 16 · 17 | Roll back to a snapshot · View update history |

<a name="upgrade"></a>

## Upgrade and recover

**Before upgrading**, finish active transfers and use option 9. Local snapshots contain files and credentials. With the container stopped, keep a protected copy of `/opt/filedrop` on another host, including `data`, `acme` and `tls`. Allow enough space for a snapshot.

- **From 1.0.15 to 1.1.0** — Run the [install command](#setup) again. Choose 1 in the installer and confirm with `UPGRADE`. This is different from option 1 in the server menu.
- **Within the same release series** — Use the dashboard or options 13–15. Updates require signed assets and confirmation. The dashboard asks for the admin password and a two-step code when enabled. A tag alone does not guarantee an installable package.
- **Recovery** — Option 10 restores a data backup. Option 16 rolls back a version using its local snapshot and archives subsequent data separately. Check old links and login after either operation.

```bash
sudo filedrop version
sudo filedrop status
sudo filedrop check-update
```

<details>
<summary>Manual signed migration from 1.0.15</summary>

Download `release.json`, `release.json.sig` and `filedrop.tar.gz` from [v1.1.0](https://github.com/MohmRzw/FileDrop/releases/tag/v1.1.0) into one directory. Verify `release.pub` independently. From a trusted checkout of v1.1.0, run the command below with the absolute path to that directory. Confirm with `UPGRADE`.

```bash
sudo bash upgrade-local.sh /absolute/path/to/bundle
```

</details>

<a name="help"></a>

## Troubleshooting

| Symptom | First check |
|---|---|
| Certificate failed | Confirm DNS and public access to TCP 80. Check option 5 and `sudo journalctl -u filedrop-renew.service`. A different HTTPS port does not free port 80. |
| Old links stop working | After changing the address with option 1, copy new links. Check expiry, pause status and remaining downloads. |
| Upload rejected | Check the per-file limit, quota, pending transfers and disk reserve. Use option 11 to inspect disk space. |
| Update worker unavailable | Wait for the first one-minute timer cycle. Refresh, then check `sudo systemctl status filedrop-update.timer`. |

<a name="demo"></a>

## Local demo

In a Python 3.12 virtual environment, run these commands from the repository root.

```bash
python -m pip install -r requirements.txt
python demo.py
```

Open the [upload page](http://127.0.0.1:5179/) or [admin dashboard](http://127.0.0.1:5179/admin). The demo password is `Preview-2026!`. Data is temporary and uploads are open. Keep the demo on localhost.

For development, see [CONTRIBUTING.md](CONTRIBUTING.md). The server uses Flask, SQLite and a single Gunicorn worker. Use a single instance with persistent local storage.

## License

FileDrop is source-available under the [FileDrop Community License v1.0](LICENSE).
Personal noncommercial hosting, customization, GitHub forks and pull requests are permitted. Keep creator credits and notices. Independent redistribution, renamed releases, sales and commercial hosting require [prior written permission](https://t.me/mohmrzw).

[v1.0.0](https://github.com/MohmRzw/FileDrop/blob/v1.0.0/LICENSE) remains MIT-licensed. The new terms cannot restrict reuse of that earlier code under MIT. Third-party licenses remain in effect.

---

<p align="center"><a href="https://github.com/MohmRzw">MohmRzw</a>　·　<a href="https://www.youtube.com/@Mohmrzw">YouTube</a>　·　<a href="https://t.me/mohmrzw">Telegram</a>　·　<a href="https://instagram.com/mohmrzw">Instagram</a></p>
