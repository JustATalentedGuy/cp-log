# CP Log

CP Log is a small, local Codeforces problem journal for competitive programmers
who solve in **VS Code with Competitive Programming Helper (CPH)**. It replaces
manual spreadsheet maintenance: submit normally, keep the problem details
automatically, and optionally note what you learned when you have time.

- **Python and C++:** use CPH's existing Submit button and shortcut.
- **Automatic metadata:** problem name/link, submission date, rating, tags,
  submission counts and acceptance statistics, including full public account history.
- **Optional review:** Outcome and Failure Mode dropdowns plus a Key Insight text box
  in VS Code. Leave any field blank, then fill it later or never.
- **Simple browsing:** a local webpage with table/card views, text search,
  spreadsheet-style filters/sorting and links to known local solution files.
- **Excel export:** one formatted, filterable Problem Log sheet, refreshed after saves.

The tool uses Python's standard library, a thin VS Code extension and plain web
assets. No pip/npm packages, AI service, time tracking or always-on account poller.
Opening your solving folder alone starts no CP Log backend or network work.

## Setup

The steps below use **Windows and PowerShell**, the currently tested environment.
macOS/Linux installation has not been validated. Keep this checkout separate from
your personal solution folder; install the extension, then use it in that folder.

### 1. Install the tools

| Tool | What it is needed for |
| --- | --- |
| [VS Code](https://code.visualstudio.com/download), version 1.105+ | Editor and extension host. Make its `code` command available on PATH. |
| [Python](https://www.python.org/downloads/windows/), version 3.12+ | CP Log backend, including when your solutions are C++. Make `python` available on PATH. Anaconda is unnecessary. |
| [Node.js LTS](https://nodejs.org/en/download), version 22+ | One-time CPH integration syntax check and developer tests. No npm install is needed. |
| [CPH](https://marketplace.visualstudio.com/items?itemName=DivyanshuAgrawal.competitive-programming-helper) | Running testcases and the existing Submit control in VS Code. |
| [Competitive Companion](https://github.com/jmerle/competitive-companion#readme) | Browser extension to send a Codeforces problem and its tests to CPH. |
| [cph-submit](https://github.com/agrawal-d/cph-submit#readme) | Browser extension for CPH's direct Codeforces submission workflow. Sign in to Codeforces in that browser. |

Use the linked browser extensions' installation instructions. First confirm CPH can
import a problem and run tests; its [upstream guide](https://github.com/agrawal-d/cph/blob/main/docs/user-guide.md)
covers CPH-specific settings. CP Log handles only Codeforces problems.

For **C++**, also install a compiler. On Windows, [MSYS2](https://www.msys2.org/)
provides GCC; in its UCRT64 terminal run:

```sh
pacman -S --needed mingw-w64-ucrt-x86_64-gcc
```

Add `C:\msys64\ucrt64\bin` to your Windows PATH if installed at the default
location, then restart VS Code. Verify `g++ --version` in a new terminal.
The [VS Code GCC guide](https://code.visualstudio.com/docs/cpp/config-mingw)
has the full compiler setup. A compiler is unnecessary for Python-only solving.

### 2. Build and install CP Log

Clone this repository, or download and extract its ZIP. With Git installed:

```powershell
git clone https://github.com/JustATalentedGuy/cp-log.git
cd cp-log
python --version
node --version
python -B scripts/package_extension.py
code --install-extension .\dist\cp-log.vsix
```

Alternatively use **Extensions → … → Install from VSIX** and select the generated
`dist/cp-log.vsix`. The package is built locally; it is not a Marketplace release.

### 3. Connect the existing CPH Submit button

From this checkout, with CPH already installed:

```powershell
$cphPath = code --locate-extension divyanshuagrawal.competitive-programming-helper
python -B scripts/integrate_cph.py "$cphPath"
```

This adds a small, nonblocking handoff to CPH's installed submission function.
CPH still performs the submission; CP Log receives only the file path, problem URL
and click time. The script checks the expected bundle shape and JavaScript syntax,
and keeps one original bundle as `extension.js.cp-log-original` beside it.
It is tested with CPH **2026.11.1795106943**. An unfamiliar bundle is refused rather
than patched blindly; report the CPH version if that happens. Reapply after CPH
updates. No CPH source or browser extension is bundled in this repository.

Run **Developer: Reload Window** in VS Code after installation/integration.

### 4. Configure your solving folder once

Open your **solution folder** in VS Code and trust it. Find your Python executable:

```powershell
python -c "import sys; print(sys.executable)"
```

In that folder's VS Code settings, merge the relevant entries below, replacing the
Python path with your own. Keep any existing working CPH compiler settings.

```json
{
  "cpLog.pythonPath": "C:/path/to/Python/python.exe",
  "cph.language.python.Command": "C:/path/to/Python/python.exe",
  "cph.language.cpp.Command": "C:/msys64/ucrt64/bin/g++.exe",
  "cph.language.cpp.Args": "-std=c++17 -O2 -Wall -Wextra"
}
```

Omit the C++ entries for Python-only use. In CPH settings, select the Codeforces
submission compiler appropriate to each language; the local executable and the
online submission compiler are separate settings.

Run **CP Log: Set Codeforces Handle** once. Only your public handle is needed;
CP Log requires no password or API key. Setup imports all submissions available
through the public [Codeforces API](https://codeforces.com/apiHelp/methods#user.status).
An interrupted import can be retried without duplicates or lost reviews.

## Everyday use

1. Send a Codeforces problem to CPH using Competitive Companion's green **+**.
   Choose Python or C++, solve it, and run CPH's testcases.
2. Use the **existing CPH Submit button or shortcut** and complete submission in
   your browser. CP Log confirms the official receipt automatically. No review
   form interrupts you; a cancelled submission is not counted.
3. Whenever useful, click the **pencil — Review Current Problem** in the editor or
   CPH panel title. Save any combination of **Outcome**, **Failure Mode** and
   **Key Insight**. Reopen an older solution to review that problem.
4. Click the **book — Open Problem Log** to browse table/cards, search, filter,
   sort or open linked code in VS Code. Opening the page or clicking **Refresh**
   also catches submissions made elsewhere or while VS Code was closed.
5. Choose **Export Excel** on the page or CPH panel to export every logged problem,
   regardless of the page's current filters. Spreadsheet edits do not sync back.

One problem has one row; repeated official submissions update its count. Outcome
is your optional self-assessment; an accepted verdict never implies "solved unaided."
For a full account recheck, use **CP Log: Sync Account**. Ordinary catch-ups page
back to the last completed sync, with no total-history cap, and preserve reviews.

## Data and troubleshooting

Logs are local and separate per solution workspace, under VS Code's
`User/globalStorage/cp-log-local.cp-log/<workspace-id>/`. Each holds `log.sqlite`,
small account/sync configuration, two coordination locks and `Problem Log.xlsx`.
The Excel action offers **Show in Folder** to locate them. Back up that folder
with VS Code closed. The browser service listens only on loopback and stops with
its owning VS Code window. Public metadata comes from Codeforces; source code
and review text are not uploaded by CP Log. CPH/cph-submit retain their own behavior.

| Symptom | Action |
| --- | --- |
| No submission logged | Check your handle and CPH handoff. Confirmation waits up to two minutes; after a delayed receipt or API outage, open/refresh the log or run Sync Account. |
| CPH integration refused after an update | Check the supported bundle above and report its version. Account sync/browsing can still work without automatic CPH capture. |
| Python cannot start | Set `cpLog.pythonPath` to an existing Python 3.12+ executable, not a launcher plus arguments. |
| Excel export is pending | Close the generated workbook in Excel, then export again; database saves are retained. |
| Code unavailable | Historical source is not downloaded. Only known workspace files or unique exact `.cph` URL/path associations are linked; missing/ambiguous files stay unavailable. |

Only publicly visible, supported Codeforces metadata can be imported. A custom CPH
metadata location can be used for new capture; old-file fallback uses the workspace's
conventional `.cph` folder. Moving the workspace changes its separate log identity.

## Development

No dependency installation is required. From this checkout:

```powershell
python -B -m unittest discover -s tests -v
$env:CP_LOG_PYTHON = python -c "import sys; print(sys.executable)"
node --test tests/test_extension.cjs tests/test_web_model.cjs
```

The real CPH bundle check is optional: set `CP_LOG_TEST_CPH_BUNDLE` to your installed
`dist/extension.js` before running Python tests. An optional Windows native-host
check is `python -B -m scripts.check_vscode_host`; set `CP_LOG_VSCODE` if Code.exe
is not in its standard per-user location. Tests use disposable fixtures, not an
account or real submissions. Runtime: `cp_log/`, `extension/`, `web/`;
packaging/integration: `scripts/`; regression checks: `tests/`.

To update, pull the latest source, rebuild the single VSIX, reinstall with
`code --install-extension .\dist\cp-log.vsix --force`, and reload VS Code. Reapply
the handoff if CPH was updated too. Existing workspace logs remain in VS Code storage.
