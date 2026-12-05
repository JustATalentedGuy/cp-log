'use strict';
const vscode = acquireVsCodeApi();
const element = id => document.getElementById(id);
function choices(id, values, selected) {
  const select = element(id);
  select.replaceChildren(new Option('Not set', ''));
  for (const value of values) select.add(new Option(value, value));
  select.value = selected;
}
window.addEventListener('message', ({data}) => {
  if (data.type === 'load') {
    element('name').textContent = data.row.name;
    element('metadata').textContent = [data.row.rating == null ? 'Unrated' : `Rating ${data.row.rating}`,
      ...data.row.tags, `${data.row.submission_count} recorded ${data.row.submission_count === 1 ? 'submission' : 'submissions'}`].join(' · ');
    choices('outcome', data.outcomes, data.row.outcome);
    choices('failure', data.failure_modes, data.row.failure_mode);
    element('insight').value = data.row.key_insight;
  }
  if (data.type === 'saved' || data.type === 'error') {
    element('save').disabled = false;
    element('message').textContent = data.type === 'saved' ? (data.export_pending ?
      'Saved. Excel needs refreshing; close the snapshot in Excel and use Export Excel.' :
      'Saved. You can edit these fields whenever you want.') : data.message;
  }
});
element('review').addEventListener('submit', event => {
  event.preventDefault();
  element('save').disabled = true;
  element('message').textContent = 'Saving…';
  vscode.postMessage({type: 'save', fields: {outcome: element('outcome').value,
    failure_mode: element('failure').value, key_insight: element('insight').value}});
});
vscode.postMessage({type: 'ready'});
