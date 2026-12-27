import { createHash } from 'node:crypto'
import { createReadStream } from 'node:fs'
import { readdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const desktopDir = path.join(root, 'apps', 'desktop')
const releaseDir = path.join(desktopDir, 'release')
const pkg = JSON.parse(await readFile(path.join(desktopDir, 'package.json'), 'utf8'))
const expected = `workspace-${pkg.version}-win-x64.exe`
const files = await readdir(releaseDir)
if (!files.includes(expected)) {
  throw new Error(`Windows installer not found: ${expected}`)
}
const filePath = path.join(releaseDir, expected)
const hash = createHash('sha256')
const sha512 = createHash('sha512')
await new Promise((resolve, reject) => {
  const stream = createReadStream(filePath)
  stream.on('data', (chunk) => { hash.update(chunk); sha512.update(chunk) })
  stream.on('end', resolve)
  stream.on('error', reject)
})
const { stat } = await import('node:fs/promises')
const info = await stat(filePath)
const generatedAt = new Date().toISOString()
const manifest = {
  generated_at: generatedAt,
  items: [{
    platform: 'windows',
    arch: 'x64',
    version: pkg.version,
    filename: expected,
    size: info.size,
    sha256: hash.digest('hex'),
  }],
}
await writeFile(path.join(releaseDir, 'downloads.json'), `${JSON.stringify(manifest, null, 2)}\n`)
const sha512Base64 = sha512.digest('base64')
const latestYml = [
  `version: ${pkg.version}`,
  'files:',
  `  - url: ${expected}`,
  `    sha512: ${sha512Base64}`,
  `    size: ${info.size}`,
  `path: ${expected}`,
  `sha512: ${sha512Base64}`,
  `releaseDate: ${generatedAt}`,
  '',
].join('\n')
await writeFile(path.join(releaseDir, 'latest.yml'), latestYml)
console.log(`Download manifest ready: ${expected} (${(info.size / 1024 / 1024).toFixed(1)} MB)`)
