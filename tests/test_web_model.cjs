'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {selectRows} = require('../web/model');
const rows = [
  {name:'Alpha', problem_id:'codeforces:1:A', platform:'codeforces', url:'', tags:['math'], rating:800, outcome:'', failure_mode:'', key_insight:'Think backwards', last_submitted:1700000000, submission_count:2},
  {name:'Beta', problem_id:'codeforces:2:A', platform:'codeforces', url:'', tags:['dp'], rating:1600, outcome:'Solved-after-hint', failure_mode:'edge-case', key_insight:'Check zero', last_submitted:1700000010, submission_count:1},
  {name:'Gamma', problem_id:'codechef:EXAM', platform:'codechef', url:'', tags:[], rating:null, outcome:'', failure_mode:'', key_insight:'', last_submitted:null, imported_date:'2026-12-04', submission_count:0},
];
const select = (filters, sort={key:'submitted',direction:'desc'}) => selectRows(rows,filters,sort).map(row=>row.name);
test('search matches ordinary text and insights without query syntax',()=>{
  assert.deepEqual(select({query:'BACKWARDS'}),['Alpha']);
  assert.deepEqual(select({query:'codeforces:2'}),['Beta']);
  assert.deepEqual(select({query:'no such text'}),[]);
});
test('filters combine tags, optional review state, failure, ratings and dates',()=>{
  assert.deepEqual(select({tag:'dp',outcome:'Solved-after-hint',failure:'edge-case',min:'1000',max:'1800'}),['Beta']);
  assert.deepEqual(select({outcome:'unreviewed'}),['Gamma','Alpha']);
  assert.deepEqual(select({from:'2026-12-04',to:'2026-12-04'}),['Gamma']);
});
test('sorts numeric values while leaving missing ratings last in either direction',()=>{
  assert.deepEqual(select({}, {key:'rating',direction:'asc'}),['Alpha','Beta','Gamma']);
  assert.deepEqual(select({}, {key:'rating',direction:'desc'}),['Beta','Alpha','Gamma']);
  assert.deepEqual(select({}, {key:'submission_count',direction:'desc'}),['Alpha','Beta','Gamma']);
  assert.deepEqual(select({}, {key:'name',direction:'desc'}),['Gamma','Beta','Alpha']);
});
test('filters by platform independently of the simple search and other filters',()=>{
  assert.deepEqual(select({platform:'codechef'}),['Gamma']);
  assert.deepEqual(select({platform:'codeforces'}),['Beta','Alpha']);
});
