'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vscode = require('vscode');

exports.run = async function () {
  const report = value => fs.writeFileSync(process.env.CP_LOG_HOST_TEST_REPORT, JSON.stringify(value));
  report({stage: 'test runner started'});
  const extension = vscode.extensions.getExtension('cp-log-local.cp-log');
  assert.ok(extension, 'VS Code must discover the development extension');
  assert.equal(extension.isActive, false, 'Folder opening must not activate the logger');
  try {
    const folder = vscode.workspace.workspaceFolders[0];
    assert.ok(vscode.workspace.isTrusted);
    let completed = 0;
    for (const suffix of ['.py', '.cpp']) {
      const file = path.join(folder.uri.fsPath, 'solution' + suffix);
      report({stage: 'handoff ' + suffix});
      // The disposable log has no handle configured: the real bridge runs but
      // the handler returns before any network check. Core watch tests cover receipts.
      await vscode.commands.executeCommand('cpLog.captureSubmission', {filePath: file,
        problemUrl: 'https://codeforces.com/contest/1903/problem/A', startedAt: 1700000000});
      completed++;
    }
    assert.equal(extension.isActive, true, 'The CPH handoff must activate CP Log');
    const commands = await vscode.commands.getCommands(true);
    assert.ok(commands.includes('cpLog.reviewCurrent'));
    assert.ok(commands.includes('cpLog.logCodeChef'));
    assert.ok(commands.includes('cpLog.openLog'));
    assert.ok(commands.includes('cpLog.export'));
    assert.equal(commands.includes('cpLog.reviewLogged'), false);
    const file = vscode.Uri.file(path.join(folder.uri.fsPath, 'solution.py'));
    report({stage: 'opening current review'});
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(file));
    await vscode.commands.executeCommand('cpLog.reviewCurrent', file);
    for (let attempt = 0; attempt < 40; attempt++) {
      if (vscode.window.tabGroups.all.some(group => group.tabs.some(tab => tab.label === 'CP Log — Review'))) break;
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    assert.ok(vscode.window.tabGroups.all.some(group => group.tabs.some(tab =>
      tab.label === 'CP Log — Review' && tab.input instanceof vscode.TabInputWebview)),
    'Current-problem review must open a native webview tab');
    const menus = extension.packageJSON.contributes.menus;
    assert.ok(menus['editor/title'].some(item => item.command === 'cpLog.reviewCurrent'));
    assert.ok(menus['editor/title'].some(item => item.command === 'cpLog.logCodeChef'));
    assert.ok(menus['view/title'].some(item => item.command === 'cpLog.reviewCurrent'));
    assert.ok(menus['view/title'].some(item => item.command === 'cpLog.logCodeChef'));
    assert.ok(menus['view/title'].some(item => item.command === 'cpLog.openLog'));
    const exported = await vscode.commands.executeCommand('cpLog.export', file);
    assert.equal(exported.export_pending, false);
    assert.ok(fs.existsSync(exported.export_path));
    report({
      status: 'passed', folder_open_inactive: true, python_cpp_handoff_commands: completed,
      review_webview_opened: true, logged_picker_removed: true, excel_export_command: true,
    });
  } catch (error) {
    report({status: 'failed', error: error.stack});
    throw error;
  }
};
