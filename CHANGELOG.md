# Changelog

## Unreleased

- Fix connecting to a saved share hanging on "Connecting…".
- Match GVFS mounts on exact server, share, user, domain, and port.
- Send a login once per attempt, time out after 30 seconds, and pause automount
  after a refused login.
- Keep a share disconnected after it is disconnected by hand.
- Open folders in Folio when it is installed.

## 1.0.2

- Render server-supplied names and helper errors as plain text.
- Bound `smbclient` browse calls with a timeout, output cap, and name filter.
- Replace `~/Shares/<label>` only when it is this plugin's owned shortcut.
- Stop telling people to recursively delete `~/Shares` on uninstall.

## 1.0.1

- Detect GVFS mounts when Samba lowercases the share name.
- Open mounted folders in Files via `uwsm-app` and the `smb://` URI instead of
  treating the GVFS fuse path as a normal directory.
- Document that the plugin never writes `/etc/fstab`.

## 1.0.0

- Add an Omarchy bar widget for saving, mounting, and unmounting SMB shares.
- Store passwords in the user keyring through libsecret, never in plugin config.
- Mount with GVFS so no root privilege is required.
- Create `~/Shares/<label>` shortcuts for connected drives.
- Automount marked shares after login.
