# CP Log

A small, local problem journal for competitive programmers who solve in **VS Code
with Competitive Programming Helper (CPH)**. Codeforces history is imported
automatically; CodeChef submissions are recorded with one manual verdict choice.
Review what you learned when it is useful.

- **Python and C++** in the same solution folder.
- **CodeChef support:** submit manually, then record the result from the open solution.
- **Automatic Codeforces history:** problem names, links, dates, ratings, tags and submission counts.
- **Optional reviews:** Outcome, Failure Mode and Key Insight, edited in VS Code.
- **Table and card views** with simple search, filters and links to your local code.
- **Excel export:** one formatted, filterable Problem Log sheet.

No AI service, pip/npm dependencies or time tracking. Opening your solution folder
alone starts no CP Log backend or network work.

CP Log is available under the [MIT License](LICENSE).

![Problem Log table with search, filters, submission statistics and Excel export](screenshots/problem-log-table.png)

## Setup — Windows

These instructions use **PowerShell**. Windows is the tested environment;
macOS/Linux setup has not been validated.

**Keep two folders separate:** this `cp-log` checkout contains the tool. Your
existing **solution folder** is where you solve problems and use the installed tool.

### 1. Install the prerequisites

| Install | Purpose |
| --- | --- |
| [VS Code 1.105+](https://code.visualstudio.com/download) | Editor; enable its `code` command on PATH. |
| [Python 3.12+](https://www.python.org/downloads/windows/) | Runs CP Log, even for C++ solutions; enable `python` on PATH. |
| [Node.js LTS 22+](https://nodejs.org/en/download) | Needed only for automatic Codeforces logging; enable `node` on PATH. |
| [CPH extension](https://marketplace.visualstudio.com/items?itemName=DivyanshuAgrawal.competitive-programming-helper) | Install in VS Code for testcases and submission. |
| [Competitive Companion](https://github.com/jmerle/competitive-companion#readme) | Install in your browser to import problems into CPH. |
| [cph-submit](https://github.com/agrawal-d/cph-submit#readme) | For Codeforces submissions through CPH; available for Chrome and Firefox. |

For Codeforces, sign in to Codeforces in your browser. For CodeChef, sign in there
and submit manually. CPH and Competitive Companion support importing
CodeChef problems; see the [CPH user guide](https://github.com/agrawal-d/cph/blob/main/docs/user-guide.md).
Keep any working CPH compiler settings.

**For C++ only:** install [MSYS2](https://www.msys2.org/), then run this in its
**UCRT64 terminal**:

```sh
pacman -S --needed mingw-w64-ucrt-x86_64-gcc
```

Add `C:\msys64\ucrt64\bin` to Windows PATH if using the default installation.
Restart VS Code. In CPH settings, set **C++ Command** to `g++` and **C++ Args** to
`-std=c++17 -O2`. See the [GCC setup guide](https://code.visualstudio.com/docs/cpp/config-mingw)
if needed. Python-only users can skip this.

### 2. Download and install CP Log

Clone with Git, or [download the ZIP](https://github.com/JustATalentedGuy/cp-log/archive/refs/heads/main.zip)
and extract it. **Choose one:**

```powershell
# With Git: run these, then stay in the cp-log folder.
git clone https://github.com/JustATalentedGuy/cp-log.git
cd cp-log
```

**Downloaded the ZIP?** Open PowerShell inside the extracted folder containing
`package.json` instead. Now run:

```powershell
python -B scripts/package_extension.py
code --install-extension .\dist\cp-log.vsix
```

Alternatively install the generated `dist/cp-log.vsix` through VS Code's
**Extensions → … → Install from VSIX**.
After installation, reload VS Code once: **Ctrl+Shift+P → Developer: Reload Window**.

### 3. Connect CPH's Submit button (Codeforces only)

Skip this step if you only use CodeChef. For automatic Codeforces logging, install
the browser's cph-submit extension, sign in to Codeforces and keep the browser open
when submitting.

In the **same PowerShell terminal, still inside `cp-log`**, run:

```powershell
$cphPath = code --locate-extension divyanshuagrawal.competitive-programming-helper
python -B scripts/integrate_cph.py "$cphPath"
```

The result should say `integrated` (or `already integrated`). This adds a small
handoff to installed CPH and keeps its original bundle as a backup. It was tested
with CPH **2026.11.1795106943**; if the script refuses an unfamiliar bundle, stop
and check for an updated CP Log release. Rerun after CPH updates, then reload VS Code.

### 4. Set up your solution folder

Open your **solution folder** in VS Code and trust it. Find your Python path:

```powershell
python -c "import sys; print(sys.executable)"
```

Use **Ctrl+Shift+P → Preferences: Open Workspace Settings (JSON)**. Merge these
entries into the existing settings, replacing the example with that Python path.
Use forward slashes; keep your other settings.

```json
{
  "cpLog.pythonPath": "C:/path/to/Python/python.exe",
  "cph.language.python.Command": "C:/path/to/Python/python.exe"
}
```

For Codeforces submissions, choose the appropriate **Submission Compiler** in CPH;
this selects the online compiler, separately from your local executable.

For Codeforces history, run **Ctrl+Shift+P → CP Log: Set Codeforces Handle** and
enter your public handle once. CP Log imports available public submissions; no
password or API key is needed. CodeChef can be logged without this step.

Setup is complete when **Open Problem Log** opens the local page. Then import and
test a problem in CPH; use CPH Submit for Codeforces or the manual log action for
CodeChef.

## Everyday use

### Solve and submit

Open a Codeforces or CodeChef problem page and click Competitive Companion's
**green +** to send it to CPH. Choose Python or C++, solve it, and run the testcases.

<details>
<summary>See where to import a problem</summary>

![Competitive Companion's green plus button on a Codeforces problem page](screenshots/competitive-companion-import.png)

</details>

For Codeforces, use CPH's **existing Submit button or shortcut** and complete
submission in your browser. CP Log confirms the official receipt automatically;
cancelled submissions are not counted.

1. Import the CodeChef problem into CPH with Competitive Companion and open its
   generated `.py` or `.cpp` solution in the trusted solution folder.
2. Submit that file on CodeChef yourself.
3. In VS Code, click the **cloud — Log CodeChef Submission** button in the editor's
   top-right toolbar. It is also in the CPH panel toolbar, the editor right-click
   menu, and the Command Palette. Choose the verdict you received.

CP Log saves the time you record the verdict, the problem link/name and code file
from CPH, plus one submission count. The verdict is user-confirmed; CodeChef did
not confirm it through an API. CodeChef rating and tags remain blank, and old
CodeChef submissions are not backfilled. Review the logged problem later if useful.

If a Codeforces contest problem has no rating/tags yet, CP Log checks current public
problem metadata weekly while syncing. It fills in newly published fields automatically;
an API outage leaves the log intact and retries on a later sync.

![CPH testcase results and its existing Submit button](screenshots/cph-test-and-submit.png)

<details>
<summary>See the “CP Log: logged” confirmation</summary>

![VS Code showing CPH and the CP Log logged status in the bottom status bar](screenshots/submission-logged-status.png)

</details>

### Review whenever useful

Click the **pencil — Review Current Problem** in the editor or CPH panel title.
Save any combination of **Outcome**, **Failure Mode** and **Key Insight**.
All are optional, editable later, and preserved during sync. To review an older
problem, reopen its solution file. A CodeChef problem must be logged with its
verdict first.

![Review Current Problem pencil button in the editor toolbar](screenshots/review-current-problem-button.png)

<details>
<summary>See the optional review panel</summary>

![VS Code review panel with Outcome, Failure Mode and Key Insight fields](screenshots/problem-review-panel.png)

</details>

### Browse and export

Click the **book — Open Problem Log**. Switch between Table/Cards, search, filter,
sort, or click a linked problem name to open its code in VS Code.

![Open Problem Log book button in the editor toolbar](screenshots/open-problem-log-button.png)

Opening the log or clicking **Refresh** also catches Codeforces submissions made
elsewhere or while VS Code was closed. **CP Log: Sync Account** rechecks the full
public Codeforces history. CodeChef submissions are added when you record them.
Each problem has one row; repeated submissions update its count.

**Export Excel** downloads every logged problem, regardless of current filters.
The snapshot also refreshes after saves. Excel edits do not update the database.

## Quick fixes and your data

| Issue | What to do |
| --- | --- |
| `python`, `node` or `code` not found | Enable it on PATH and reopen PowerShell/VS Code. Node is only needed for Codeforces integration. |
| Submission not logged | Check your handle and CPH integration. Confirmation waits up to two minutes; after a delay or API outage, Refresh or Sync Account. Retry interrupted imports safely. |
| CodeChef log or review action is missing | Reload VS Code; open a trusted `.py`/`.cpp` file imported through CPH. Right-click in the editor to find **Log CodeChef Submission**. Log the verdict before reviewing. |
| CodeChef problem context is missing | Import the problem with Competitive Companion. Keep the solution in the open workspace and use CPH's configured General → Save Location for its `.prob` metadata (the default is under the solution folder). |
| CPH integration refused | Check the CPH version above and the release notes for an updated integration. Manual CodeChef logging and browsing still work. |
| Python cannot start | Set `cpLog.pythonPath` to an existing Python 3.12+ executable, without command arguments. |
| Excel export pending | Close the workbook and export again. Database saves are retained. |
| Code unavailable | Historical source is not downloaded. Missing or ambiguous files stay unlinked. |

Logs are separate per solution folder and stored locally. **Export Excel → Show in
Folder** locates the database and workbook; back up that folder with VS Code closed.
Moving your solution folder changes its log identity. CP Log uploads neither source
code nor review text; CPH/browser extensions handle submission separately. Only
public, supported Codeforces metadata can be imported. CodeChef records are manual;
they are not backfilled from a CodeChef account.
