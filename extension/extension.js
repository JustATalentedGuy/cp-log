'use strict';
const vscode = require('vscode');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {Backend} = require('./backend');
const {readContext, problemId} = require('./context');

const CHEF_VERDICTS = [
  {label: 'Accepted', value: 'OK'}, {label: 'Wrong Answer', value: 'WRONG_ANSWER'},
  {label: 'Time Limit Exceeded', value: 'TIME_LIMIT_EXCEEDED'}, {label: 'Runtime Error', value: 'RUNTIME_ERROR'},
  {label: 'Compilation Error', value: 'COMPILATION_ERROR'}, {label: 'Other', value: 'OTHER'},
];

let currentWatch, status, generation = 0;
const backends = new Map();

function currentResource(resource) {
  if (resource?.scheme === 'file') return resource;
  const active = vscode.window.activeTextEditor?.document;
  if (active && !active.isClosed && active.uri.scheme === 'file') return active.uri;
  const visible = (vscode.window.visibleTextEditors || []).filter(editor =>
    !editor.document.isClosed && editor.document.uri.scheme === 'file');
  return visible.length === 1 ? visible[0].document.uri : undefined;
}

function rootForEditor(resource) {
  const uri = currentResource(resource);
  const folder = uri && vscode.workspace.getWorkspaceFolder(uri);
  return folder || (vscode.workspace.workspaceFolders?.length === 1 ? vscode.workspace.workspaceFolders[0] : undefined);
}

function getBackend(context, folder) {
  if (!folder) throw new Error('Open your CP workspace first.');
  if (!vscode.workspace.isTrusted) throw new Error('Trust the workspace before running CP Log.');
  const root = folder.uri.fsPath;
  const config = vscode.workspace.getConfiguration('cpLog', folder.uri);
  const cph = vscode.workspace.getConfiguration('cph', folder.uri);
  const candidates = [config.get('pythonPath'), cph.get('language.python.Command'),
    path.join(root, '.venv', 'Scripts', 'python.exe'), path.join(root, '.venv', 'bin', 'python')];
  const python = candidates.find(value => typeof value === 'string' && value.trim() && fs.existsSync(value)) || 'python';
  const key = `${root}\0${python}`;
  if (!backends.has(key)) {
    const identity = process.platform === 'win32' ? root.toLowerCase() : root;
    const hash = crypto.createHash('sha256').update(identity).digest('hex').slice(0, 16);
    backends.set(key, new Backend(python, context.extensionPath, root,
      path.join(context.globalStorageUri.fsPath, hash)));
  }
  return backends.get(key);
}

function showStatus(text, tooltip = '') {
  if (!status) status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 1);
  status.text = text;
  status.tooltip = tooltip;
  status.command = 'cpLog.reviewCurrent';
  status.show();
}

function activeContext(folder, resource) {
  const uri = currentResource(resource);
  if (!uri || uri.scheme !== 'file') throw new Error('Open a Python or C++ solution first.');
  if (!folder) throw new Error('Open your CP workspace first.');
  const same = (a, b) => process.platform === 'win32' ? a.toLowerCase() === b.toLowerCase() : a === b;
  const editors = [vscode.window.activeTextEditor, ...(vscode.window.visibleTextEditors || [])];
  if (!editors.some(editor => editor && !editor.document.isClosed && same(editor.document.uri.fsPath, uri.fsPath))) {
    throw new Error('Select an open Python or C++ solution to review.');
  }
  const saveLocation = vscode.workspace.getConfiguration('cph', uri).get('general.saveLocation', '');
  return readContext(folder.uri.fsPath, uri.fsPath, saveLocation);
}

async function captureSubmission(context, receipt) {
  if (!receipt || typeof receipt.filePath !== 'string' || typeof receipt.problemUrl !== 'string' ||
      !Number.isSafeInteger(receipt.startedAt) || receipt.startedAt <= 0) {
    throw new Error('Invalid CPH submission handoff.');
  }
  // Only an explicit CPH handoff activates this command. Never resubmit from it.
  let expected;
  try { expected = problemId(receipt.problemUrl); } catch { return; }
  const resource = vscode.Uri.file(receipt.filePath);
  const folder = vscode.workspace.getWorkspaceFolder(resource);
  if (!folder) return;
  const saveLocation = vscode.workspace.getConfiguration('cph', resource).get('general.saveLocation', '');
  const capture = readContext(folder.uri.fsPath, receipt.filePath, saveLocation);
  if (capture.problem_id !== expected) throw new Error('CPH problem context changed; no file link was guessed.');
  const backend = getBackend(context, folder);
  const state = await backend.request('state').promise;
  if (!state.handle) {
    showStatus('CP Log: set handle once', 'Run CP Log: Set Codeforces Handle. CPH submission continues normally.');
    return;
  }
  currentWatch?.cancel();
  const thisWatch = ++generation;
  showStatus('$(sync~spin) CP Log: waiting', 'Waiting up to two minutes for a confirmed submission. No review is required.');
  currentWatch = backend.request('watch', {...capture, started_at: receipt.startedAt}, event => {
    if (thisWatch !== generation) return;
    if (event.status === 'confirmed') showStatus('$(check) CP Log: logged',
      event.code_linked ? 'Review whenever you want, or leave all fields blank.' : 'Recorded; the submitted code file could not be confirmed.');
  });
  const result = await currentWatch.promise;
  if (thisWatch !== generation) return;
  if (result.status === 'not-confirmed') showStatus('CP Log: not confirmed', result.reason || 'No submission was confirmed. Cancelled submissions are not logged. Use Sync later if needed.');
  if (result.status === 'recorded-pending') showStatus('CP Log: verdict pending', 'Submission saved. Use Sync later to refresh the verdict.');
  if (result.sync_error) showStatus('CP Log: logged; account sync pending', result.sync_error);
}

async function review(context, resource) {
  const folder = rootForEditor(resource);
  const capture = activeContext(folder, resource);
  const backend = getBackend(context, folder);
  const state = await backend.request('state').promise;
  const row = state.problems.find(item => item.problem_id === capture.problem_id);
  if (!row) throw new Error(capture.problem_id.startsWith('codechef:')
    ? 'This CodeChef problem is not logged yet. Use Log CodeChef Submission first, then open Review Current Problem.'
    : 'This problem is not logged yet. Use Sync after the submission is publicly visible.');
  const panel = vscode.window.createWebviewPanel('cpLog.review', 'CP Log — Review', vscode.ViewColumn.Beside,
    {enableScripts: true, localResourceRoots: [vscode.Uri.file(path.join(context.extensionPath, 'extension'))]});
  const assetUri = name => panel.webview.asWebviewUri(vscode.Uri.file(path.join(context.extensionPath, 'extension', name))).toString();
  const nonce = crypto.randomBytes(16).toString('hex');
  panel.webview.html = `<!doctype html><html lang="en"><head><meta charset="UTF-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${panel.webview.cspSource}; script-src 'nonce-${nonce}';">
    <link rel="stylesheet" href="${assetUri('review.css')}"><title>Problem review</title></head>
    <body><main><p class="eyebrow">PROBLEM LOG</p><h1 id="name">Review</h1><p id="metadata"></p>
    <p class="hint">All fields are optional. Save what is useful now, edit it later, or leave it blank.</p>
    <form id="review"><label for="outcome">Outcome <span>optional</span></label><select id="outcome"></select>
    <label for="failure">Failure Mode <span>optional</span></label><select id="failure"></select>
    <label for="insight">Key Insight <span>optional</span></label>
    <textarea id="insight" rows="7" placeholder="What changed your thinking? What cue will you recognize next time?"></textarea>
    <div class="actions"><button id="save" type="submit">Save review</button></div>
    <p id="message" role="status" aria-live="polite"></p></form></main>
    <script nonce="${nonce}" src="${assetUri('review.js')}"></script></body></html>`;
  let disposed = false;
  const listener = panel.webview.onDidReceiveMessage(async message => {
    if (message?.type === 'ready') panel.webview.postMessage({type: 'load', row,
      outcomes: state.outcomes, failure_modes: state.failure_modes});
    if (message?.type !== 'save') return;
    try {
      const result = await backend.request('review', {problem_id: row.problem_id, fields: message.fields}).promise;
      if (!disposed) panel.webview.postMessage({type: 'saved', export_pending: result.export_pending});
    } catch (error) {
      if (!disposed) panel.webview.postMessage({type: 'error', message: error.message});
    }
  });
  panel.onDidDispose(() => { disposed = true; listener.dispose(); });
}

async function logCodeChef(context, resource) {
  const folder = rootForEditor(resource);
  const capture = activeContext(folder, resource);
  if (!capture.problem_id.startsWith('codechef:')) {
    throw new Error('Open a CodeChef problem in CPH and submit it on CodeChef first.');
  }
  const verdict = await vscode.window.showQuickPick(CHEF_VERDICTS, {
    title: `Record CodeChef result · ${capture.name || capture.problem_id.slice(9)}`,
    placeHolder: 'Choose the verdict from your completed CodeChef submission',
    ignoreFocusOut: true,
  });
  if (!verdict) return;
  const backend = getBackend(context, folder);
  const result = await backend.request('manual_codechef', {
    code: capture, verdict: verdict.value, submitted_at: Math.floor(Date.now() / 1000),
  }).promise;
  showStatus('$(check) CP Log: CodeChef logged', 'Manually recorded from the verdict you selected. CodeChef did not confirm this through an API.');
  vscode.window.showInformationMessage(`CP Log: recorded CodeChef ${verdict.label}.`);
  return result;
}

async function syncAccount(backend) {
  showStatus('$(sync~spin) CP Log: syncing account');
  const result = await backend.request('sync', {full: true}, event => {
    if (event.status === 'syncing') showStatus('$(sync~spin) CP Log: syncing account',
      `${event.fetched} submissions checked. Saved reviews are preserved.`);
  }).promise;
  if (result.status === 'sync-in-progress') {
    showStatus('CP Log: sync already running', 'Another log window is updating this account.');
    return result;
  }
  if (result.metadata_error) showStatus('CP Log: ratings/tags pending', result.metadata_error);
  else showStatus('$(check) CP Log: account synced', `${result.stats.recorded_submissions} submissions across ${result.stats.problems} problems.`);
  vscode.window.showInformationMessage(result.metadata_error
    ? `CP Log: ${result.stats.problems} problems and ${result.stats.recorded_submissions} submissions synced. Rating/tag refresh will retry later.`
    : `CP Log: ${result.stats.problems} problems and ${result.stats.recorded_submissions} submissions. Account history is up to date.`);
  return result;
}

function activate(context) {
  const commands = {
    // Compatibility alias for an existing user shortcut. CPH's shared handoff
    // starts capture exactly once, for both its button and keyboard command.
    'cpLog.submit': () => vscode.commands.executeCommand('cph.submitToCodeForces'),
    'cpLog.captureSubmission': receipt => captureSubmission(context, receipt),
    'cpLog.reviewCurrent': resource => review(context, resource),
    'cpLog.logCodeChef': resource => logCodeChef(context, resource),
    'cpLog.openLog': async resource => {
      const backend = getBackend(context, rootForEditor(resource));
      const url = await backend.openPage();
      if (!await vscode.env.openExternal(vscode.Uri.parse(url))) throw new Error('Could not open the local log in your browser.');
    },
    'cpLog.export': async resource => {
      const backend = getBackend(context, rootForEditor(resource));
      const result = await backend.request('export').promise;
      if (result.export_pending) throw new Error(result.export_error);
      vscode.window.showInformationMessage('Excel snapshot is ready. It includes every logged problem.', 'Open', 'Show in Folder').then(choice => {
        const uri = vscode.Uri.file(result.export_path);
        if (choice === 'Open') vscode.env.openExternal(uri);
        if (choice === 'Show in Folder') vscode.commands.executeCommand('revealFileInOS', uri);
      });
      return result;
    },
    'cpLog.configure': async () => {
      const backend = getBackend(context, rootForEditor());
      const state = await backend.request('state').promise;
      const handle = await vscode.window.showInputBox({title: 'Codeforces handle',
        prompt: 'One-time setup for public submission metadata. No API key is needed.', value: state.handle,
        validateInput: value => /^[A-Za-z0-9_.-]{3,24}$/.test(value.trim()) ? undefined : 'Enter a valid Codeforces handle.'});
      if (handle === undefined) return;
      await backend.request('configure', {handle: handle.trim()}).promise;
      await syncAccount(backend);
    },
    'cpLog.sync': async () => {
      const backend = getBackend(context, rootForEditor());
      return syncAccount(backend);
    },
  };
  for (const [id, callback] of Object.entries(commands)) context.subscriptions.push(
    vscode.commands.registerCommand(id, async (...args) => {
      try { return await callback(...args); }
      catch (error) {
        showStatus('CP Log: needs attention', error.message);
        if (id !== 'cpLog.submit' && id !== 'cpLog.captureSubmission') vscode.window.showErrorMessage(error.message);
      }
    }));
}

function deactivate() {
  ++generation;
  currentWatch?.cancel();
  for (const backend of backends.values()) backend.dispose();
  backends.clear();
  status?.dispose();
  status = undefined;
}

module.exports = {activate, deactivate, logCodeChef};
