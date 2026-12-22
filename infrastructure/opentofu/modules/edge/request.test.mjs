// node --test infrastructure/opentofu/modules/edge/request.test.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const template = readFileSync(new URL('./request.js.tftpl', import.meta.url), 'utf8')

function visit(rewrite, uri, { allowed = [], ip = '203.0.113.7' } = {}) {
  const code = template
    .replace('${jsonencode(allowed_cidrs)}', JSON.stringify(allowed))
    .replace('${jsonencode(rewrite)}', JSON.stringify(rewrite))
  const handler = new Function(`${code}; return handler`)()
  const answer = handler({ viewer: { ip }, request: { uri } })
  return answer.uri ?? answer.statusCode
}

test('an application in the browser gets its one page for every address', () => {
  const app = { kind: 'app' }
  assert.equal(visit(app, '/'), '/index.html')
  assert.equal(visit(app, '/users/7'), '/index.html')
  assert.equal(visit(app, '/assets/index-4f2a.js'), '/assets/index-4f2a.js')
})

test('a site of pages gets the page of the folder', () => {
  const pages = { kind: 'pages' }
  assert.equal(visit(pages, '/docs/'), '/docs/index.html')
  assert.equal(visit(pages, '/'), '/index.html')
  assert.equal(visit(pages, '/about'), '/about/index.html') // about.html is published here too
  assert.equal(visit(pages, '/logo.png'), '/logo.png')
})

test('a service that does not know its path never sees it', () => {
  const strip = { kind: 'strip', prefix: '/api' }
  assert.equal(visit(strip, '/api'), '/')
  assert.equal(visit(strip, '/api/orders/7'), '/orders/7')
})

test('only listed addresses enter a private environment', () => {
  const none = { kind: 'none' }
  const allowed = ['203.0.113.0/24', '198.51.100.7/32']
  assert.equal(visit(none, '/', { allowed }), '/')
  assert.equal(visit(none, '/', { allowed, ip: '198.51.100.7' }), '/')
  assert.equal(visit(none, '/', { allowed, ip: '198.51.100.8' }), 403)
})
