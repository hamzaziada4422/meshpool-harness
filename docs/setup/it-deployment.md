# Deploying meshpool in your organization

This page is for IT teams. It covers the machine-wide policy file, the silent Windows install and an Intune example.

## The policy file

A policy file fixes some settings for every user of a computer. Users see these settings marked "Set by your
organization" and cannot change them. A policy value always wins over what a user saved.

meshpool reads the file when it starts and checks it again when it changes. Restart meshpool after a change to be
sure every part uses the new values.

| System  | Location                                             |
|---------|------------------------------------------------------|
| macOS   | `/Library/Application Support/meshpool/policy.json`  |
| Windows | `C:\ProgramData\meshpool\policy.json` (the ProgramData folder Windows reports, not the `%ProgramData%` variable) |
| Linux   | `/etc/meshpool/policy.json`                          |

These locations are fixed. A user cannot move them with an environment variable.

The environment variable `MESHPOOL_POLICY` is for meshpool's own tests only. It is used only when
`MESHPOOL_POLICY_TEST=1` is also set and no file exists at the location above. It never replaces or turns off a
policy file you installed. For a pilot group, install the file on the pilot computers only.

Put the file where only administrators can write it. Users need to be able to read it.

- Windows: on the `C:\ProgramData\meshpool` folder, give Administrators and SYSTEM full control and Users read only.
  Turn off inherited permissions so users cannot add or change files there.
- macOS and Linux: the file and its folder should be owned by root, with mode `644` for the file and `755` for the
  folder (`sudo chown -R root /etc/meshpool` and `sudo chmod 644 /etc/meshpool/policy.json`, or the macOS path).

### Keys

Every key is optional. Leave a key out to keep the normal behavior for it.

| Key | Type | Example | What it does |
|-----|------|---------|--------------|
| `base_url` | string (http or https address) | `"https://llm.example.com/v1"` | The model endpoint. Users cannot change it. |
| `allowed_models` | list of strings | `["deepseek-v4.1-flash", "qwen3-coder"]` | Only these models show in the model list and only these can be used, also from the command line. A new chat or a model pick outside the list is refused. If a user's default model or a saved chat's model is not in the list, the first one is used. |
| `max_permission_mode` | `"ask"`, `"accept-edits"` or `"full"` | `"accept-edits"` | The most an agent may do without asking. A higher choice is lowered to this one, also for chats that were saved with it. `"ask"` locks the setting. |
| `connectors_enabled` | true or false | `false` | `false`: no connectors (GitHub, Jira, Notion and so on) run, including servers a user typed into mcp.json and a project's `.mcp.json`, and users cannot add or turn on MCP servers. The tools that come with meshpool keep working. |
| `web_access` | true or false | `false` | `false`: meshpool never searches the web, opens web pages or uses online apps. The model endpoint still works. |
| `profile` | string (letters, digits, `.`, `_`, `-`) | `"default"` | The model or harness profile meshpool uses, the same as the `MH_PROFILE` setting. Users cannot change it. Use `"teams"` for desk staff: no Code mode, no agent picker, two model choices (Fast and Best, set with `MH_TEAMS_FAST_MODEL` and `MH_TEAMS_BEST_MODEL`), no developer agents or skills, and plain permission labels. |
| `update_channel` | `"stable"`, `"beta"` or `"off"` | `"off"` | `stable`: normal automatic updates. `beta`: pre-releases are offered too, and install only when the user clicks. `off`: no automatic update checks or downloads. Use `off` when you ship updates yourself. |
| `crash_reports` | true or false | `true` | Turns the opt-in crash reports and daily health summary on or off for everyone. They are sent only when a crash report address is also set (`MH_CRASH_ENDPOINT`). They hold the version, the system, feature names, error codes and model speed. They never hold messages, file names, file contents or replies. |
| `support_endpoint` | string (https address) | `"https://support.example.com/meshpool"` | "Report this" sends a private report to this address instead of opening a public GitHub issue. The user sees the whole report and confirms before anything is sent. |

A full example:

```json
{
  "base_url": "https://llm.example.com/v1",
  "allowed_models": ["deepseek-v4.1-flash"],
  "max_permission_mode": "accept-edits",
  "connectors_enabled": false,
  "web_access": true,
  "update_channel": "off",
  "crash_reports": false,
  "support_endpoint": "https://support.example.com/meshpool"
}
```

### What a private support report holds

The report is JSON, sent with a POST request over HTTPS from the user's computer:

- `note`: what the user wrote
- `version`: the meshpool version
- `os`: the system name and version
- `step`: the step that failed, when there is one
- `log`: the last 200 lines of the app log, with keys, tokens and passwords hidden

Your endpoint should answer with a 2xx status. Any other answer tells the user the report was not sent.

### A file with a mistake fails closed

If the file cannot be read, is not valid JSON, is not a JSON object, has a value of the wrong type or has an unknown
`max_permission_mode`, meshpool writes the problem to its log and starts with the safest choices:

- no Full access and no Accept edits: every chat starts in Ask
- no connectors, and no new MCP servers

None of the other keys in that file are applied. Fix the file and meshpool picks it up the next time it reads it.

Keys meshpool does not know are written to the log and ignored, so a newer policy file still works with an older
version.

If there is no file, nothing changes.

## Silent install on Windows

The installer installs for the signed-in user, in `%LOCALAPPDATA%\Programs\meshpool`. It needs no administrator rights.

Run it silently with `/S`:

```
Meshpool-Setup.exe /S
```

To pick the folder, add `/D=` as the last option, with no quotes even if the path has spaces:

```
Meshpool-Setup.exe /S /D=C:\Users\sam\AppData\Local\Programs\meshpool
```

A silent install does not add a Desktop shortcut. It adds the Start menu shortcut and the `meshpool` terminal command.

To remove meshpool silently:

```
"%LOCALAPPDATA%\Programs\meshpool\Uninstall Meshpool.exe" /S
```

## Intune example

Deploy the app and the policy file as two parts. The app installs for each user. The policy file needs administrator
rights, so it goes out as a separate script that runs as the system.

### 1. The app (Win32 app)

1. Put `Meshpool-Setup.exe` in a folder and package it with the Microsoft Win32 Content Prep Tool:
   `IntuneWinAppUtil.exe -c .\meshpool -s Meshpool-Setup.exe -o .\out`
2. In Intune, add a Windows app (Win32) and upload `Meshpool-Setup.intunewin`.
3. Program:
   - Install command: `Meshpool-Setup.exe /S`
   - Uninstall command: `"%LOCALAPPDATA%\Programs\meshpool\Uninstall Meshpool.exe" /S`
   - Install behavior: User
4. Detection rule: Registry, key `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Uninstall\Meshpool`,
   detection method "Key exists".
5. Assign it to your user groups.

### 2. The policy file (PowerShell script)

In Intune, go to Devices, Scripts and add a Windows PowerShell script with these settings:

- Run this script using the logged on credentials: No (it runs as the system)
- Run script in 64 bit PowerShell host: Yes

```powershell
$dir = Join-Path $env:ProgramData "meshpool"
New-Item -ItemType Directory -Force -Path $dir | Out-Null

$policy = @'
{
  "base_url": "https://llm.example.com/v1",
  "max_permission_mode": "accept-edits",
  "connectors_enabled": false,
  "update_channel": "off",
  "support_endpoint": "https://support.example.com/meshpool"
}
'@
$file = Join-Path $dir "policy.json"
[System.IO.File]::WriteAllText($file, $policy, (New-Object System.Text.UTF8Encoding($false)))

# administrators and the system may change it; users may only read it
icacls $dir /inheritance:r /grant:r "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-545:(OI)(CI)RX" | Out-Null
```

Assign the script to the device groups that get meshpool. Users get the new values the next time meshpool starts.

## macOS and Linux

Copy `policy.json` to the location in the table above with your device management tool (for example a Jamf script
or a configuration management tool). Make it owned by root and readable by everyone:

```
sudo mkdir -p "/Library/Application Support/meshpool"
sudo cp policy.json "/Library/Application Support/meshpool/policy.json"
sudo chmod 644 "/Library/Application Support/meshpool/policy.json"
```
