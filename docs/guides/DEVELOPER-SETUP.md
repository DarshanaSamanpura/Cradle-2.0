# Developer Setup Guide — Initial Setup

This guide walks you through installing all prerequisites and running `make install` to fully set up the project.

`make install` sets up everything in one step: Python virtual environment (`backend/.venv`), SDK into it, and frontend dependencies (`frontend/node_modules`).

---

## Prerequisites

Install each of the following before running `make install`.

| # | Tool | Required for | Minimum version |
|---|------|-------------|-----------------|
| 1 | Python | Backend, virtual environment | 3.12+ |
| 2 | Node.js + npm | Frontend (Vite 6 + React 19) | Node 18+, npm 9+ |
| 3 | GNU Make | Running `make` commands | Any |

---

## 1. Python

Python 3.12 or later is required for the backend virtual environment.

<details>
<summary>Windows</summary>

**Option A — Python installer (recommended)**

1. Go to [python.org/downloads](https://www.python.org/downloads/)
2. Download **Python 3.12** or later
3. Run the installer
4. ✅ Check **"Add Python to PATH"** before clicking Install — this is easy to miss

**Option B — Chocolatey**

If you already have Chocolatey installed (see [§4 GNU Make](#4-gnu-make)):

```cmd
choco install python
```

**Verify:**

```cmd
python --version
```

Expected output: `Python 3.12.x` or later.

</details>

<details>
<summary>Linux</summary>

**Debian / Ubuntu**

```bash
sudo apt-get update
sudo apt-get install python3 python3-pip python3-venv
```

**Fedora / RHEL / CentOS**

```bash
sudo dnf install python3 python3-pip
```

**Arch Linux**

```bash
sudo pacman -S python python-pip
```

**Verify:**

```bash
python3 --version
```

Expected output: `Python 3.12.x` or later.

> If your distro ships an older Python, use [pyenv](https://github.com/pyenv/pyenv) to install 3.12+
> alongside your system Python without replacing it.

</details>

---

## 2. Node.js and npm

Node.js 18 or later is required for the frontend (Vite 6 + React 19). npm is bundled with Node.js — no separate install needed.

<details>
<summary>Windows</summary>

**Option A — Node.js installer (recommended)**

1. Go to [nodejs.org](https://nodejs.org/)
2. Download the **LTS** release (v18 or later)
3. Run the installer — npm is included automatically

**Option B — Chocolatey**

```cmd
choco install nodejs
```

**Verify:**

```cmd
node --version
npm --version
```

Expected: `node` v18 or later, `npm` v9 or later.

</details>

<details>
<summary>Linux</summary>

**Recommended — nvm (Node Version Manager)**

nvm lets you install and switch Node versions without root access:

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash
```

Restart your terminal, then:

```bash
nvm install --lts
nvm use --lts
```

**Debian / Ubuntu (system package)**

```bash
curl -fsSL https://deb.nodesource.com/setup_lts.x | sudo -E bash -
sudo apt-get install -y nodejs
```

**Fedora / RHEL**

```bash
sudo dnf install nodejs npm
```

**Arch Linux**

```bash
sudo pacman -S nodejs npm
```

**Verify:**

```bash
node --version
npm --version
```

Expected: `node` v18 or later, `npm` v9 or later.

</details>

---

## 3. GNU Make

Make is used to run all project setup and maintenance commands.

<details>
<summary>Windows</summary>

If you encounter this error:

```cmd
'make' is not recognized as an internal or external command,
operable program or batch file.
```

follow the steps below.

**Prerequisites:** Windows 10 / 11, Administrator access, Command Prompt (CMD)

---

**Step 1 — Open Command Prompt as Administrator**

- Press `Win + S`
- Search for `cmd`
- Right-click **Command Prompt** → **Run as administrator**

---

**Step 2 — Check if Chocolatey is already installed**

```cmd
choco --version
```

If a version number appears, skip to **Step 5**.

If you see `'choco' is not recognized`, continue below.

---

**Step 3 — Clean broken Chocolatey installation (if required)**

Sometimes Chocolatey exists but PATH is broken. Run:

```cmd
rmdir /S /Q C:\ProgramData\chocolatey
```

---

**Step 4 — Install Chocolatey**

```cmd
@"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -Command "Set-ExecutionPolicy Bypass -Scope Process -Force; [System.Net.ServicePointManager]::SecurityProtocol = 3072; iex ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))"
```

Once complete — close Command Prompt and open a new one, then verify:

```cmd
choco --version
```

---

**Step 5 — Install GNU Make**

```cmd
choco install make -y
```

---

**Step 6 — Verify**

```cmd
make --version
```

Expected output:

```
GNU Make x.x.x
```

---

**Troubleshooting — `choco` installed but not recognised**

```cmd
setx /M PATH "%PATH%;C:\ProgramData\chocolatey\bin"
```

Then close and reopen CMD and retry `choco --version`.

</details>

<details>
<summary>Linux</summary>

Make is available through the standard package manager on all major distributions.

**Debian / Ubuntu**

```bash
sudo apt-get update
sudo apt-get install make
```

**Fedora / RHEL / CentOS**

```bash
sudo dnf install make
```

For older CentOS/RHEL using `yum`:

```bash
sudo yum install make
```

**Arch Linux**

```bash
sudo pacman -S make
```

**Verify:**

```bash
make --version
```

Expected output:

```
GNU Make x.x.x
```

</details>

---

## Running Project Setup

Once all prerequisites are installed, navigate to the project directory and run:

<details>
<summary>Windows</summary>

```cmd
cd C:\path\to\your\project
make install
```

Example:

```cmd
cd C:\Users\Alex\Documents\cradle-1.2.1
make install
```

</details>

<details>
<summary>Linux</summary>

```bash
cd /path/to/your/project
make install
```

Example:

```bash
cd /home/alex/projects/cradle-1.2.1
make install
```

</details>

`make install` sets up the Python virtual environment, installs the backend SDK, and installs all frontend npm packages in one step.
