'use strict';
const {spawn} = require('node:child_process');

class Backend {
  constructor(python, appRoot, workspace, dataDir) {
    Object.assign(this, {python, appRoot, workspace, dataDir});
    this.children = new Set();
  }

  request(action, fields = {}, onEvent = () => {}) {
    const child = spawn(this.python, ['-B', '-m', 'cp_log', '--workspace', this.workspace,
      '--data-dir', this.dataDir, 'bridge'], {
      cwd: this.appRoot, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'],
    });
    this.children.add(child);
    let stopped = false;
    const promise = new Promise((resolve, reject) => {
      let stdout = '', stderr = '', last, done = false;
      const finish = (error, value) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        this.children.delete(child);
        error ? reject(error) : resolve(value);
      };
      let timer;
      const armTimeout = () => { clearTimeout(timer); timer = setTimeout(() => {
        child.kill();
        finish(new Error('CP Log timed out. Try Sync later.'));
      }, action === 'watch' ? 140_000 : action === 'sync' ? 45000 : 20000); };
      armTimeout();
      child.stdout.setEncoding('utf8');
      child.stderr.setEncoding('utf8');
      child.stdout.on('data', chunk => {
        stdout += chunk;
        if (stdout.length > 4_000_000) { child.kill(); finish(new Error('CP Log response was too large.')); return; }
        let end;
        while ((end = stdout.indexOf('\n')) >= 0) {
          const line = stdout.slice(0, end).trim();
          stdout = stdout.slice(end + 1);
          if (!line) continue;
          try { last = JSON.parse(line); if (action === 'sync' || action === 'watch') armTimeout(); onEvent(last); }
          catch { child.kill(); finish(new Error('CP Log returned an invalid response.')); return; }
        }
      });
      child.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-2000); });
      child.once('error', error => finish(new Error(`Cannot start Python: ${error.message}`)));
      child.stdin.on('error', () => {}); // A missing interpreter can close stdin immediately.
      child.once('close', code => {
        if (stopped) return finish(null, {status: 'cancelled'});
        if (code || last?.error) return finish(new Error(last?.error || stderr || 'CP Log failed.'));
        finish(last ? null : new Error('CP Log returned no result.'), last);
      });
      child.stdin.end(JSON.stringify({action, ...fields}));
    });
    return {promise, cancel() { stopped = true; child.kill(); }};
  }

  openPage() {
    if (this.page && !this.page.child.killed && this.page.child.exitCode === null) return this.page.promise;
    const child = spawn(this.python, ['-B', '-m', 'cp_log', '--workspace', this.workspace,
      '--data-dir', this.dataDir, '--owner-pipe', 'serve'], {
      cwd: this.appRoot, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'],
    });
    this.children.add(child);
    const page = {child};
    this.page = page;
    page.promise = new Promise((resolve, reject) => {
      let buffer = '', stderr = '', ready = false;
      const fail = error => { clearTimeout(timer); reject(error); };
      const timer = setTimeout(() => { child.kill(); fail(new Error('The local log page did not start.')); }, 15000);
      child.stdout.setEncoding('utf8'); child.stderr.setEncoding('utf8');
      child.stdout.on('data', chunk => {
        if (ready) return;
        buffer += chunk;
        if (buffer.length > 8192) { child.kill(); fail(new Error('Invalid local page response.')); return; }
        const end = buffer.indexOf('\n');
        if (end < 0) return;
        try {
          const response = JSON.parse(buffer.slice(0, end));
          if (response.error) throw new Error(response.error);
          const url = new URL(response.url);
          if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || !url.port || !url.hash) throw new Error('Invalid local log address.');
          ready = true; clearTimeout(timer); resolve(url.href);
        } catch (error) { child.kill(); fail(error); }
      });
      child.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-1000); });
      child.stdin.on('error', () => {});
      child.once('error', error => fail(new Error(`Cannot start the local log: ${error.message}`)));
      child.once('close', () => {
        this.children.delete(child);
        if (this.page === page) this.page = undefined;
        if (!ready) fail(new Error(stderr || 'The local log stopped before it was ready.'));
      });
    });
    return page.promise;
  }

  dispose() { for (const child of this.children) { child.stdin.end(); child.kill(); } }
}
module.exports = {Backend};
