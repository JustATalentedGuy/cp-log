'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const normalized = value => process.platform === 'win32' ? value.toLowerCase() : value;

function problemId(raw) {
  const url = new URL(raw);
  if (url.protocol === 'https:' && (url.hostname === 'codechef.com' || url.hostname === 'www.codechef.com')) {
    const match = url.pathname.match(/^\/problems\/([A-Z0-9_]+)\/?$/i);
    if (!match) throw new Error('This CodeChef problem URL is not supported.');
    return `codechef:${match[1].toUpperCase()}`;
  }
  if (!['https:', 'http:'].includes(url.protocol) ||
      !(url.hostname === 'codeforces.com' || url.hostname.endsWith('.codeforces.com'))) {
    throw new Error('This CPH problem is not Codeforces or CodeChef.');
  }
  const match = url.pathname.match(/^\/(?:contest|gym)\/(\d+)\/problem\/([a-z][a-z0-9]*)\/?$/i) ||
    url.pathname.match(/^\/problemset\/(?:problem|gymProblem)\/(\d+)\/([a-z][a-z0-9]*)\/?$/i);
  if (!match || Number(match[1]) <= 0) throw new Error('This Codeforces URL is not supported.');
  return `codeforces:${Number(match[1])}:${match[2].toUpperCase()}`;
}

function insideWorkspace(workspace, file) {
  const root = fs.realpathSync(workspace);
  const target = fs.realpathSync(file);
  const relative = path.relative(normalized(root), normalized(target));
  if (relative === '..' || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative) ||
      !fs.statSync(target).isFile()) throw new Error('Code must be an existing file inside this workspace.');
  return target;
}

function readContext(workspace, file, saveLocation = '') {
  insideWorkspace(workspace, file);
  if (!['.py', '.cpp', '.cc', '.cxx'].includes(path.extname(file).toLowerCase())) {
    throw new Error('Submit & Log supports Python and C++ files.');
  }
  const directory = saveLocation || path.join(path.dirname(file), '.cph');
  const prefix = `.${path.basename(file)}_`;
  // CPH hashes the exact path string. Fall back only to matching basenames in
  // this one metadata directory to tolerate Windows path casing differences.
  const exact = `${prefix}${crypto.createHash('md5').update(file).digest('hex')}.prob`;
  const names = fs.readdirSync(directory).filter(name =>
    normalized(name).startsWith(normalized(prefix)) && name.endsWith('.prob'));
  names.sort((a, b) => Number(b === exact) - Number(a === exact));
  const matches = [];
  for (const metadataName of names) {
    const raw = jsonFile(path.join(directory, metadataName));
    if (typeof raw.srcPath !== 'string' ||
        normalized(path.resolve(raw.srcPath)) !== normalized(path.resolve(file))) continue;
    const id = problemId(raw.url);
    let name = typeof raw.name === 'string' && raw.name.trim() ? raw.name.trim() : '';
    if (!name && id.startsWith('codechef:')) name = id.slice('codechef:'.length).replaceAll('_', ' ');
    matches.push({problem_id: id, url: new URL(raw.url).href.replace(/\/$/, ''), name, code_path: path.resolve(file)});
  }
  if (!matches.length) throw new Error('No matching CPH problem metadata was found for this file.');
  if (new Set(matches.map(item => item.problem_id)).size !== 1) {
    throw new Error('Multiple CPH problem URLs match this file; no association was guessed.');
  }
  return matches[0];
}

function jsonFile(file) {
  if (fs.statSync(file).size > 2_000_000) throw new Error('CPH metadata is unexpectedly large.');
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

module.exports = {readContext, problemId, insideWorkspace};
