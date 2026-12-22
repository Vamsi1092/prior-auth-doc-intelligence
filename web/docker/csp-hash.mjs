// Build step: allow exactly the inline script in dist/index.html (the theme bootstrap that avoids
// a flash of the wrong theme) by pinning its SHA-256 in the Content-Security-Policy, instead of
// opening script-src to 'unsafe-inline'. Usage: node docker/csp-hash.mjs <dist/index.html> <conf>
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'

const [htmlPath, confPath] = process.argv.slice(2)
const html = readFileSync(htmlPath, 'utf8')
const hashes = [...html.matchAll(/<script(?![^>]*\ssrc=)[^>]*>([\s\S]*?)<\/script>/g)].map(
  (m) => `'sha256-${createHash('sha256').update(m[1]).digest('base64')}'`,
)
const conf = readFileSync(confPath, 'utf8').replace('__INLINE_SCRIPT_HASHES__', hashes.join(' '))
writeFileSync(confPath, conf)
console.log(`CSP: pinned ${hashes.length} inline script(s)`)
