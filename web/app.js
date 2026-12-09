'use strict';
const $ = id => document.getElementById(id);
const {selectRows, pretty} = LogModel;
const token = location.hash.slice(1) || sessionStorage.getItem('cpLogToken') || '';
if (location.hash) { sessionStorage.setItem('cpLogToken', token); history.replaceState(null, '', location.pathname); }
let data = {problems: [], stats: {}}, view = 'table', sort = {key: 'submitted', direction: 'desc'};
let syncTimer;
const number = value => new Intl.NumberFormat().format(value);

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}
function notice(message, error = false) {
  $('notice').textContent = message;
  $('notice').hidden = !message;
  $('notice').setAttribute('role', error ? 'alert' : 'status');
}
async function request(route, method = 'GET') {
  const response = await fetch(route, {method, headers: {Authorization: 'Bearer ' + token},
    cache: 'no-store', signal: AbortSignal.timeout(10000)});
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.error || 'The local log is unavailable. Reopen it from VS Code.');
  }
  return response;
}
function safeHref(raw, code = false) {
  try {
    const url = new URL(raw);
    if (code ? url.protocol === 'vscode:' && url.hostname === 'file' :
      url.protocol === 'https:' && (url.hostname === 'codeforces.com' || url.hostname.endsWith('.codeforces.com') ||
        url.hostname === 'codechef.com' || url.hostname === 'www.codechef.com')) return url.href;
  } catch {}
  return null;
}
function problem(record, heading = false) {
  const container = element('div');
  const link = safeHref(record.code_uri, true);
  const name = element(link ? 'a' : 'span', 'problem-name', record.name);
  if (link) { name.href = link; name.title = `Open ${record.code_name} in VS Code`; }
  if (heading) { const title = element('h2'); title.append(name); container.append(title); }
  else container.append(name);
  const meta = element('div', 'problem-meta');
  const official = safeHref(record.url);
  if (official) {
    const external = element('a', '', record.platform === 'codechef' ? 'CodeChef' : 'Codeforces');
    external.href = official; external.target = '_blank'; external.rel = 'noreferrer noopener';
    meta.append(external);
  }
  meta.append(element('span', '', record.problem_id.split(':').slice(1).join('')));
  if (!link) meta.append(element('span', '', 'Code unavailable'));
  container.append(meta);
  return container;
}
function tags(record) {
  const list = element('div', 'tags');
  for (const tag of record.tags) list.append(element('span', 'tag', tag));
  if (!record.tags.length) list.append(element('span', 'muted', '—'));
  return list;
}
function outcome(record) {
  return element('span', record.outcome ? 'outcome' + (record.outcome === 'Unsolved' ? ' unsolved' : '') : 'muted',
    record.outcome ? pretty(record.outcome) : 'Not reviewed');
}
function dateParts(record) {
  const date = record.last_submitted != null ? new Date(record.last_submitted * 1000) :
    record.imported_date ? new Date(record.imported_date + 'T12:00:00') : null;
  if (!date || !Number.isFinite(date.getTime())) return {date: 'Not recorded', time: ''};
  return {date: new Intl.DateTimeFormat(undefined, {day: '2-digit', month: 'short', year: 'numeric'}).format(date),
    time: record.last_submitted != null ? new Intl.DateTimeFormat(undefined, {hour: '2-digit', minute: '2-digit'}).format(date) : ''};
}
function rating(record) {
  return element('span', record.rating == null ? 'muted' : 'rating', record.rating == null ? '—' : String(record.rating));
}
function tableRow(record) {
  const row = element('tr'), submitted = dateParts(record);
  const date = element('td', 'date', submitted.date);
  if (submitted.time) date.append(element('small', '', submitted.time));
  const name = element('td'); name.append(problem(record));
  const platform = element('td'); platform.append(element('span', 'platform-badge', record.platform === 'codechef' ? 'CodeChef' : 'Codeforces'));
  const difficulty = element('td', 'numeric'); difficulty.append(rating(record));
  const tag = element('td'); tag.append(tags(record));
  const attempts = element('td', 'numeric', number(record.submission_count));
  attempts.title = 'Distinct official submission IDs recorded in this log';
  const result = element('td'); result.append(outcome(record));
  const failure = element('td', record.failure_mode ? 'failure' : 'muted', record.failure_mode ? pretty(record.failure_mode) : '—');
  const insight = element('td', record.key_insight ? 'insight' : 'muted', record.key_insight || '—');
  row.append(date, name, platform, difficulty, tag, attempts, result, failure, insight);
  return row;
}
function card(record) {
  const item = element('article', 'card');
  const header = element('div', 'card-header'); header.append(problem(record, true), rating(record));
  const review = element('div', 'card-review'); review.append(outcome(record));
  review.prepend(element('span', 'platform-badge', record.platform === 'codechef' ? 'CodeChef' : 'Codeforces'));
  if (record.failure_mode) review.append(element('span', 'failure', pretty(record.failure_mode)));
  const insight = element('p', record.key_insight ? 'insight' : 'insight muted', record.key_insight || 'No insight added. Review whenever it is useful.');
  const bottom = element('div', 'card-bottom');
  bottom.append(element('time', '', dateParts(record).date), element('span', '', `${number(record.submission_count)} ${record.submission_count === 1 ? 'submission' : 'submissions'} recorded`));
  item.append(header, tags(record), review, insight, bottom);
  return item;
}
function filters() {
  return {query: $('search').value, platform: $('platform').value, tag: $('tag').value, outcome: $('outcome').value, failure: $('failure').value,
    min: $('min').value, max: $('max').value, from: $('from').value, to: $('to').value};
}
function render() {
  const chosen = filters(), rows = selectRows(data.problems, chosen, sort);
  $('rows').replaceChildren(...(view === 'table' ? rows.map(tableRow) : []));
  $('cards').replaceChildren(...(view === 'cards' ? rows.map(card) : []));
  $('table-container').hidden = !rows.length || view !== 'table';
  $('cards').hidden = !rows.length || view !== 'cards';
  $('empty').hidden = rows.length > 0;
  $('empty-title').textContent = data.problems.length ? 'No matching problems' : 'No problems logged yet';
  $('empty-copy').textContent = data.problems.length ? 'Try another search or clear your filters.' : 'Submit with CPH, then refresh this page.';
  $('results').textContent = `${number(rows.length)} of ${number(data.problems.length)} problems`;
  $('clear').hidden = !Object.values(chosen).some(Boolean);
  const advanced = [chosen.failure, chosen.min, chosen.max, chosen.from, chosen.to].filter(Boolean).length;
  $('filter-count').textContent = advanced ? String(advanced) : '';
  for (const header of document.querySelectorAll('th[data-key]')) {
    if (header.dataset.key === sort.key) header.setAttribute('aria-sort', sort.direction === 'asc' ? 'ascending' : 'descending');
    else header.removeAttribute('aria-sort');
  }
  const value = `${sort.key}:${sort.direction}`;
  $('sort-custom')?.remove();
  if (![...$('sort').options].some(option => option.value === value)) {
    const title = [...document.querySelectorAll('th[data-key]')].find(header => header.dataset.key === sort.key)?.textContent;
    const option = new Option(`${title} (${sort.direction === 'asc' ? 'A–Z' : 'Z–A'})`, value);
    option.id = 'sort-custom'; $('sort').add(option);
  }
  $('sort').value = value;
}
function fillChoices(id, values, placeholder, selected) {
  const select = $(id);
  select.replaceChildren(new Option(placeholder, ''));
  if (id === 'outcome') select.add(new Option('Not reviewed', 'unreviewed'));
  for (const value of values) select.add(new Option(id === 'tag' ? value : pretty(value), value));
  if (selected && ![...select.options].some(option => option.value === selected)) select.add(new Option(pretty(selected), selected));
  select.value = selected;
}
async function refresh(sync = false) {
  clearTimeout(syncTimer);
  $('refresh').disabled = true;
  try {
    if (sync) await request('/api/sync', 'POST');
    data = await (await request('/api/log')).json();
    const chosen = filters(); // Preserve filter edits made while the update was in flight.
    $('workspace').textContent = data.workspace;
    $('total').textContent = number(data.stats.problems);
    $('accepted').textContent = number(data.stats.accepted_problems);
    $('submissions').textContent = number(data.stats.recorded_submissions);
    $('platform').value = chosen.platform;
    fillChoices('tag', [...new Set(data.problems.flatMap(row => row.tags))].sort(), 'All tags', chosen.tag);
    fillChoices('outcome', data.outcomes, 'All outcomes', chosen.outcome);
    fillChoices('failure', data.failure_modes, 'All failure modes', chosen.failure);
    if (data.account_sync?.running) {
      notice(`Updating your Codeforces account… ${number(data.account_sync.fetched || 0)} submissions checked. You can keep browsing.`);
      syncTimer = setTimeout(() => refresh(), 1000); // Only during this finite update.
    } else if (data.account_sync?.error) notice('Showing saved data. ' + data.account_sync.error, true);
    else if (data.account_sync?.metadata_error) notice('Submission history synced. Codeforces ratings/tags could not be refreshed; your saved data is safe. ' + data.account_sync.metadata_error, true);
    else if (data.account_configured && !data.history_complete) notice('Account history is incomplete. Refresh to finish loading it.');
    else notice(data.export_pending ? 'The Excel snapshot needs updating. Choose Export Excel; close the snapshot in Excel first if it is open.' : '');
    render();
  } catch (error) {
    if (data.account_sync) data.account_sync.running = false;
    notice(error.name === 'TypeError' || error.name === 'TimeoutError' ? 'The local log is unavailable. Reopen it from VS Code, then refresh.' : error.message, true);
    $('results').textContent = 'Could not refresh the log';
  } finally { $('refresh').disabled = !!data.account_sync?.running; }
}
$('refresh').addEventListener('click', () => refresh(true));
$('export').addEventListener('click', async () => {
  $('export').disabled = true;
  try {
    const blob = await (await request('/api/export')).blob();
    const url = URL.createObjectURL(blob), download = element('a');
    download.href = url; download.download = 'Problem Log.xlsx'; document.body.append(download); download.click(); download.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    notice('Excel export downloaded. It includes every logged problem; spreadsheet edits do not update the log.');
  } catch (error) { notice(error.message, true); }
  finally { $('export').disabled = false; }
});
for (const id of ['search', 'platform', 'tag', 'outcome', 'failure', 'min', 'max', 'from', 'to']) $(id).addEventListener('input', render);
$('clear').addEventListener('click', () => {
  for (const id of ['search', 'platform', 'tag', 'outcome', 'failure', 'min', 'max', 'from', 'to']) $(id).value = '';
  render();
});
$('filters-toggle').addEventListener('click', () => {
  $('filters').hidden = !$('filters').hidden;
  $('filters-toggle').setAttribute('aria-expanded', String(!$('filters').hidden));
});
for (const name of ['table', 'card']) $(name + '-view').addEventListener('click', () => {
  view = name === 'table' ? 'table' : 'cards';
  $('table-view').setAttribute('aria-pressed', String(view === 'table'));
  $('card-view').setAttribute('aria-pressed', String(view === 'cards'));
  render();
});
$('sort').addEventListener('change', () => {
  const [key, direction] = $('sort').value.split(':'); sort = {key, direction}; render();
});
for (const header of document.querySelectorAll('th[data-key]')) header.querySelector('button').addEventListener('click', () => {
  const key = header.dataset.key;
  sort = {key, direction: sort.key === key ? (sort.direction === 'asc' ? 'desc' : 'asc') :
    ['name', 'platform', 'tags', 'outcome', 'failure_mode', 'key_insight'].includes(key) ? 'asc' : 'desc'};
  render();
});
refresh(true);
