(function (root) {
  'use strict';
  const pretty = value => value ? value.replaceAll('-', ' ').replace(/^./, letter => letter.toUpperCase()) : 'Not reviewed';
  function dateKey(row) {
    if (row.last_submitted != null) {
      const date = new Date(row.last_submitted * 1000);
      return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
    }
    return row.imported_date || '';
  }
  function selectRows(rows, filters, sort) {
    const query = (filters.query || '').trim().toLocaleLowerCase();
    const collator = new Intl.Collator(undefined, {numeric: true, sensitivity: 'base'});
    return rows.map((row, index) => ({row, index})).filter(({row}) => {
      const date = dateKey(row);
      return (!query || [row.name, row.problem_id, row.url, ...row.tags, row.outcome,
        row.failure_mode, row.key_insight].join(' ').toLocaleLowerCase().includes(query)) &&
        (!filters.platform || row.platform === filters.platform) &&
        (!filters.tag || row.tags.includes(filters.tag)) &&
        (!filters.outcome || (filters.outcome === 'unreviewed' ? !row.outcome : row.outcome === filters.outcome)) &&
        (!filters.failure || row.failure_mode === filters.failure) &&
        (filters.min === '' || filters.min == null || (row.rating != null && row.rating >= Number(filters.min))) &&
        (filters.max === '' || filters.max == null || (row.rating != null && row.rating <= Number(filters.max))) &&
        (!filters.from || (date && date >= filters.from)) && (!filters.to || (date && date <= filters.to));
    }).sort((a, b) => {
      let left, right;
      if (sort.key === 'submitted') {
        left = a.row.last_submitted ?? (a.row.imported_date ? Date.parse(a.row.imported_date + 'T00:00:00') / 1000 : null);
        right = b.row.last_submitted ?? (b.row.imported_date ? Date.parse(b.row.imported_date + 'T00:00:00') / 1000 : null);
      } else { left = a.row[sort.key]; right = b.row[sort.key]; }
      // Missing ratings/dates stay at the bottom in either direction.
      if (left == null && right != null) return 1;
      if (right == null && left != null) return -1;
      if (Array.isArray(left)) left = left.join(', ');
      if (Array.isArray(right)) right = right.join(', ');
      const compared = typeof left === 'number' && typeof right === 'number' ? left - right :
        collator.compare(String(left ?? ''), String(right ?? ''));
      return (sort.direction === 'asc' ? compared : -compared) || a.index - b.index;
    }).map(item => item.row);
  }
  const api = {selectRows, pretty, dateKey};
  if (typeof module !== 'undefined') module.exports = api;
  else root.LogModel = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
