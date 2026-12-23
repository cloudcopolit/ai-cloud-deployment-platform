// What people do most: open the projects, one project, its environments and one deployment.
//   k6 run -e API=http://localhost:8000 -e TOKENS=/path/to/tokens.txt e2e/load/api.js
// TOKENS is the output of data.py: one signed-in user per line.
import http from 'k6/http'
import { check } from 'k6'
import { SharedArray } from 'k6/data'

const API = __ENV.API || 'http://localhost:8000'
const tokens = new SharedArray('tokens', () => open(__ENV.TOKENS).trim().split('\n'))

export const options = {
  scenarios: {
    browsing: {
      executor: 'ramping-arrival-rate',
      startRate: 2,
      timeUnit: '1s',
      preAllocatedVUs: 50,
      maxVUs: 200,
      stages: [
        { target: Number(__ENV.RATE || 10), duration: '10s' },
        { target: Number(__ENV.RATE || 10), duration: __ENV.DURATION || '40s' },
      ],
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.001'],
    'http_req_duration{page:projects}': ['p(95)<300'],
    'http_req_duration{page:project}': ['p(95)<300'],
    'http_req_duration{page:environments}': ['p(95)<300'],
    'http_req_duration{page:deployments}': ['p(95)<300'],
    'http_req_duration{page:deployment}': ['p(95)<300'],
  },
}

function get(path, page, headers) {
  const response = http.get(`${API}${path}`, { headers, tags: { page } })
  check(response, { [`${page} answers`]: (r) => r.status === 200 })
  return response.json()
}

export default function () {
  const headers = { Authorization: `Bearer ${tokens[__ITER % tokens.length]}` }
  const projects = get('/projects', 'projects', headers)
  const project = projects[__ITER % projects.length].id
  get(`/projects/${project}`, 'project', headers)
  get(`/projects/${project}/environments`, 'environments', headers)
  const deployments = get(`/projects/${project}/deployments`, 'deployments', headers)
  get(`/deployments/${deployments[0].id}`, 'deployment', headers)
}
