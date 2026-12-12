import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const SW_BUILD_PATTERN = /\/\*__INFOTRUST_BUILD__\*\/[\s\S]*?\/\*__INFOTRUST_BUILD_END__\*\//

/**
 * Stamps dist/sw.js with a build id derived from the emitted bundle and the list of
 * fingerprinted JS/CSS files to precache. A new deployment therefore always ships a
 * byte-different service worker, which makes browsers install it and retire the old
 * caches, while the shell and its assets are captured together.
 */
function serviceWorkerBuildManifest(): Plugin {
  let outDir = 'dist'
  let precache: string[] = []
  return {
    name: 'infotrust-sw-build',
    apply: 'build',
    configResolved(config) {
      outDir = join(config.root, config.build.outDir)
    },
    generateBundle(_options, bundle) {
      precache = Object.keys(bundle)
        .filter((file) => file.startsWith('assets/') && /\.(js|css)$/.test(file))
        .map((file) => `/${file}`)
        .sort()
    },
    writeBundle() {
      const swPath = join(outDir, 'sw.js')
      const indexHtml = readFileSync(join(outDir, 'index.html'), 'utf8')
      const id = createHash('sha256').update(indexHtml).update(precache.join('\n')).digest('hex').slice(0, 16)
      const source = readFileSync(swPath, 'utf8')
      if (!SW_BUILD_PATTERN.test(source)) {
        throw new Error('infotrust-sw-build: BUILD placeholder not found in public/sw.js')
      }
      writeFileSync(swPath, source.replace(SW_BUILD_PATTERN, JSON.stringify({ id, precache })))
    },
  }
}

// Dev proxy target; override with VITE_PROXY_TARGET (e.g. a second API on another port).
const proxyTarget = process.env.VITE_PROXY_TARGET || 'http://localhost:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss(), serviceWorkerBuildManifest()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: proxyTarget,
        changeOrigin: true,
      },
      '/metrics': {
        target: proxyTarget,
        changeOrigin: true,
      },
    },
  },
})
