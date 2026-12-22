// Merge service: takes an ordered list of video URLs, downloads each to a
// temporary directory, concatenates with ffmpeg (re-encoding to a common
// H.264/AAC profile when codecs differ), uploads the result to a public
// file host (tmpfiles.org), and returns the public URL.
//
// The temp files are deleted immediately after upload. Only the final URL
// is stored in the database — never the merged media itself.
//
// Serverless-friendly: the ffmpeg binary is resolved from the bundled
// @ffmpeg-installer platform package (shipped on Vercel via
// outputFileTracingIncludes — see next.config.ts), an FFMPEG_PATH env
// override, or the system PATH (local development). Stream properties are
// parsed from `ffmpeg -i` output — no ffprobe binary required.
//
// IMPORTANT: the installer package is loaded via a runtime createRequire()
// so no bundler (Turbopack/webpack) ever parses @ffmpeg-installer/ffmpeg —
// its index.js resolves the binary with __dirname-based dynamic requires,
// which breaks production builds ("server relative imports are not
// implemented yet").

import { spawn } from 'child_process'
import { mkdir, rm, writeFile, stat } from 'fs/promises'
import { join } from 'path'
import { tmpdir } from 'os'
import { randomUUID } from 'crypto'
import { createRequire } from 'module'
import { accessSync, constants as fsConstants, copyFileSync, chmodSync, createWriteStream } from 'fs'
import { Readable, Transform } from 'stream'
import { lookup } from 'dns/promises'
import { isIP } from 'net'

const TMPFILES_ENDPOINT = 'https://tmpfiles.org/api/v1/upload'

interface UploadResult {
  url: string // direct download URL
}

interface ProbeResult {
  codec: string
  width: number
  height: number
  pixFmt: string
  audioCodec: string
  fps: number
  duration: number
}

// ─── ffmpeg binary resolution ───────────────────────────────────────────────

let cachedFfmpegPath: string | undefined

/**
 * Some serverless images strip the exec bit from traced node_modules files.
 * Copy the binary to a writable dir (/tmp) and chmod it when needed.
 */
function ensureExecutable(p: string): string {
  try {
    accessSync(p, fsConstants.X_OK)
    return p
  } catch {
    try {
      const dest = join(tmpdir(), `mcp-ffmpeg-${process.platform}-${process.arch}`)
      copyFileSync(p, dest)
      chmodSync(dest, 0o755)
      return dest
    } catch {
      return p
    }
  }
}

/** Cheap sanity check: the binary must actually run. */
function spawnOk(bin: string): Promise<boolean> {
  return new Promise((resolve) => {
    const proc = spawn(bin, ['-version'], { stdio: 'ignore' })
    proc.on('error', () => resolve(false))
    proc.on('close', (code) => resolve(code === 0))
  })
}

async function resolveFfmpegPath(): Promise<string> {
  if (cachedFfmpegPath !== undefined) return cachedFfmpegPath

  const candidates: string[] = []

  // 1) explicit env override (self-hosted / custom images)
  if (process.env.FFMPEG_PATH) candidates.push(process.env.FFMPEG_PATH)

  // 2) bundled static binary — loaded through a runtime require that no
  //    bundler can statically analyze (see file header). On Vercel the
  //    package + platform binary arrive via outputFileTracingIncludes.
  try {
    const req = createRequire(join(process.cwd(), 'package.json'))
    const mod = req('@ffmpeg-installer/ffmpeg') as { path?: string }
    if (mod?.path) {
      candidates.push(mod.path)
    } else {
      throw new Error('no path exported')
    }
  } catch {
    // installer package missing — look for the platform binary directly
    try {
      const direct = join(
        process.cwd(),
        'node_modules',
        '@ffmpeg-installer',
        `${process.platform}-${process.arch}`,
        'ffmpeg',
      )
      accessSync(direct)
      candidates.push(direct)
    } catch {
      // neither present — system PATH fallback below
    }
  }

  // 3) system PATH (local dev / self-hosted)
  candidates.push('ffmpeg')

  for (const candidate of candidates) {
    const bin = candidate === 'ffmpeg' ? candidate : ensureExecutable(candidate)
    if (await spawnOk(bin)) {
      cachedFfmpegPath = bin
      return bin
    }
  }

  cachedFfmpegPath = 'ffmpeg'
  return 'ffmpeg'
}

// ─── stream probing via `ffmpeg -i` ─────────────────────────────────────────

const VIDEO_CODECS_OK = new Set(['h264', 'hevc', 'vp8', 'vp9', 'av1', 'mpeg4', 'mpeg2video'])

interface ParsedStreams {
  codec: string
  width: number
  height: number
  pixFmt: string
  fps: number
  audioCodec: string
  duration: number
}

function parseStreamInfo(stderr: string): ParsedStreams {
  let codec = 'unknown'
  let width = 0
  let height = 0
  let pixFmt = 'yuv420p'
  let fps = 30
  let audioCodec = 'none'
  let duration = 0

  const durM = stderr.match(/Duration:\s*(\d+):(\d+):([\d.]+)/)
  if (durM) {
    duration = Number(durM[1]) * 3600 + Number(durM[2]) * 60 + Number(durM[3])
  }

  // Video stream lines, e.g.:
  // Stream #0:0(und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(progressive), 1920x1080 [SAR 1:1 DAR 16:9], 2000 kb/s, 30 fps, 30 tbr
  const videoRe = /Video:\s*([a-z0-9_]+)/gi
  let m: RegExpExecArray | null
  while ((m = videoRe.exec(stderr)) !== null) {
    const c = m[1]
    if (VIDEO_CODECS_OK.has(c)) {
      codec = c
      // Grab the same line for pixel format + dimensions + fps.
      const lineStart = stderr.lastIndexOf('Stream', m.index)
      const lineEnd = stderr.indexOf('\n', m.index)
      const line = stderr.slice(lineStart >= 0 ? lineStart : m.index, lineEnd > 0 ? lineEnd : undefined)
      const dim = line.match(/,\s*([a-z0-9_]+)(?:\([a-z_]+\))?,\s*(\d+)x(\d+)/i)
      if (dim) {
        pixFmt = dim[1].toLowerCase()
        width = Number(dim[2])
        height = Number(dim[3])
      }
      const fpsM = line.match(/([\d.]+)\s*fps/i) || line.match(/([\d.]+)\s*tbr/i)
      if (fpsM) fps = Math.round(Number(fpsM[1])) || 30
      break
    }
  }

  const audioM = stderr.match(/Audio:\s*([a-z0-9_]+)/i)
  if (audioM) audioCodec = audioM[1].toLowerCase()

  return { codec, width, height, pixFmt, fps, audioCodec, duration }
}

async function probeVideo(path: string, ffmpegBin: string): Promise<ProbeResult> {
  const out = await new Promise<string>((resolve) => {
    const proc = spawn(ffmpegBin, ['-hide_banner', '-i', path, '-f', 'null', '-'], {
      stdio: ['ignore', 'pipe', 'pipe'],
    })
    let err = ''
    proc.stderr.on('data', (d) => (err += d.toString()))
    proc.on('error', () => resolve(err))
    proc.on('close', () => resolve(err))
  })
  const parsed = parseStreamInfo(out)
  if (parsed.codec === 'unknown') {
    throw new Error(`ffmpeg probe failed for ${path}: no video stream detected`)
  }
  return parsed
}

function runFFmpeg(
  bin: string,
  args: string[],
): Promise<{ stdout: string; stderr: string; code: number }> {
  return new Promise((resolve) => {
    const proc = spawn(bin, ['-y', '-hide_banner', '-loglevel', 'error', ...args], {
      stdio: ['ignore', 'pipe', 'pipe'],
    })
    let out = ''
    let err = ''
    proc.stdout.on('data', (d) => (out += d.toString()))
    proc.stderr.on('data', (d) => (err += d.toString()))
    proc.on('error', () => resolve({ stdout: out, stderr: err, code: -1 }))
    proc.on('close', (code) => resolve({ stdout: out, stderr: err, code: code ?? -1 }))
  })
}

const MAX_SOURCE_VIDEO_BYTES = 250 * 1024 * 1024
const MAX_TOTAL_SOURCE_BYTES = 500 * 1024 * 1024
const MAX_REDIRECTS = 3

function isPublicIpAddress(address: string): boolean {
  const version = isIP(address)
  if (version === 4) {
    const [a, b, c] = address.split('.').map(Number)
    return !(
      a === 0 || a === 10 || a === 127 || a >= 224 ||
      (a === 100 && b >= 64 && b <= 127) ||
      (a === 169 && b === 254) ||
      (a === 172 && b >= 16 && b <= 31) ||
      (a === 192 && (b === 0 || b === 168 || (b === 88 && c === 99))) ||
      (a === 198 && (b === 18 || b === 19 || b === 51)) ||
      (a === 203 && b === 0 && c === 113)
    )
  }
  if (version === 6) {
    const normalized = address.toLowerCase()
    if (normalized === '::' || normalized === '::1') return false
    if (normalized.startsWith('::ffff:')) return isPublicIpAddress(normalized.slice(7))
    if (!/^[23]/.test(normalized) || normalized.startsWith('2001:db8:')) return false
    return !(
      normalized.startsWith('fc') || normalized.startsWith('fd') ||
      /^fe[89ab]/.test(normalized) || normalized.startsWith('ff')
    )
  }
  return false
}

async function assertPublicHttpsUrl(rawUrl: string): Promise<URL> {
  let parsed: URL
  try {
    parsed = new URL(rawUrl)
  } catch {
    throw new Error('source URL is invalid')
  }
  if (parsed.protocol !== 'https:' || parsed.username || parsed.password || (parsed.port && parsed.port !== '443')) {
    throw new Error('source URL must use public HTTPS without embedded credentials or a custom port')
  }
  const host = parsed.hostname.replace(/^\[|\]$/g, '').toLowerCase()
  if (host === 'localhost' || host.endsWith('.localhost') || host.endsWith('.local') || host.endsWith('.internal')) {
    throw new Error('private or local source hosts are not allowed')
  }
  const addresses = await lookup(host, { all: true, verbatim: true })
  if (!addresses.length || addresses.some((entry) => !isPublicIpAddress(entry.address))) {
    throw new Error('source host resolves to a private, reserved, or non-public IP address')
  }
  return parsed
}

async function downloadTo(url: string, destPath: string, maxBytes = MAX_SOURCE_VIDEO_BYTES): Promise<number> {
  let currentUrl = url
  let res: Response | undefined
  for (let redirects = 0; redirects <= MAX_REDIRECTS; redirects++) {
    await assertPublicHttpsUrl(currentUrl)
    res = await fetch(currentUrl, { redirect: 'manual', signal: AbortSignal.timeout(120_000) })
    if (res.status >= 300 && res.status < 400) {
      const location = res.headers.get('location')
      if (!location || redirects === MAX_REDIRECTS) throw new Error('source URL redirected too many times or without a location')
      currentUrl = new URL(location, currentUrl).toString()
      continue
    }
    break
  }
  if (!res || !res.ok || !res.body) {
    throw new Error(`download failed: HTTP ${res?.status ?? 'unknown'} for source URL`)
  }
  const declaredLength = Number(res.headers.get('content-length') || 0)
  if (declaredLength > maxBytes) throw new Error('source video exceeds the configured download limit')

  const nodeReadable = Readable.fromWeb(res.body as unknown as import('stream/web').ReadableStream)
  const ws = createWriteStream(destPath, { flags: 'wx' })
  let downloaded = 0
  const limiter = new Transform({
    transform(chunk: Buffer, _encoding, callback) {
      downloaded += chunk.length
      if (downloaded > maxBytes) {
        callback(new Error('source video exceeded the configured download limit'))
        return
      }
      callback(null, chunk)
    },
  })
  await new Promise<void>((resolve, reject) => {
    nodeReadable.on('error', reject)
    limiter.on('error', reject)
    ws.on('error', reject)
    ws.on('finish', () => resolve())
    nodeReadable.pipe(limiter).pipe(ws)
  }).catch(async (error) => {
    nodeReadable.destroy()
    limiter.destroy()
    ws.destroy()
    const { rm } = await import('fs/promises')
    await rm(destPath, { force: true }).catch(() => {})
    throw error
  })
  return downloaded
}

async function uploadToHost(
  filePath: string,
  filename: string,
): Promise<string> {
  const fileBuf = await import('fs/promises').then((m) => m.readFile(filePath))

  // multipart/form-data built manually for tmpfiles.org
  const boundary = `----mcpboundary${randomUUID().replace(/-/g, '')}`
  const parts: Buffer[] = []

  const fileHeader =
    `--${boundary}\r\n` +
    `Content-Disposition: form-data; name="file"; filename="${filename}"\r\n` +
    `Content-Type: application/octet-stream\r\n\r\n`
  parts.push(Buffer.from(fileHeader, 'utf8'))
  parts.push(fileBuf)
  parts.push(Buffer.from(`\r\n--${boundary}--\r\n`, 'utf8'))

  const body = Buffer.concat(parts)

  const res = await fetch(TMPFILES_ENDPOINT, {
    method: 'POST',
    headers: {
      'Content-Type': `multipart/form-data; boundary=${boundary}`,
      'Content-Length': String(body.length),
      'User-Agent': 'mcp-media-gen/1.0',
    },
    body,
  })

  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new Error(`upload failed: HTTP ${res.status} ${text.slice(0, 200)}`)
  }

  // Response shape: {"status":"success","data":{"url":"https://tmpfiles.org/<id>/<filename>"}}
  let json: { status?: string; data?: { url?: string } }
  try {
    json = await res.json()
  } catch {
    const text = await res.text().catch(() => '')
    throw new Error(`upload: bad response ${text.slice(0, 200)}`)
  }
  if (json.status !== 'success' || !json.data?.url) {
    throw new Error(`upload: ${JSON.stringify(json).slice(0, 200)}`)
  }

  // tmpfiles.org/<id>/<filename> is the page URL, not the direct file URL.
  // The direct URL is https://tmpfiles.org/dl/<id>/<filename> — but it requires
  // a per-upload hash. We scrape it from the page's HTML.
  const pageUrl = json.data.url
  const directUrl = await scrapeDirectUrl(pageUrl).catch(() => pageUrl)
  return directUrl
}

async function scrapeDirectUrl(pageUrl: string): Promise<string> {
  // pageUrl: https://tmpfiles.org/<id>/<filename>
  // Fetch the page, find the canonical direct link in the HTML.
  const res = await fetch(pageUrl, {
    headers: { 'User-Agent': 'mcp-media-gen/1.0' },
  })
  if (!res.ok) throw new Error(`page fetch HTTP ${res.status}`)
  const html = await res.text()
  // Look for the direct download URL with the embedded hash.
  // tmpfiles pages contain a meta refresh or anchor with /dl/<hash>/...
  const m = html.match(/https?:\/\/tmpfiles\.org\/dl\/[A-Za-z0-9._-]+\/[A-Za-z0-9._-]+\/[A-Za-z0-9._-]+/)
  if (m) return m[0]
  // Fallback: construct /dl/<id>/<filename> without the hash (works for some files)
  const fallback = pageUrl.replace(/^(https:\/\/tmpfiles\.org)\//, '$1/dl/')
  return fallback
}

export interface MergeOptions {
  urls: string[]
  outName?: string
  onProgress?: (p: { stage: string; progress: number; message?: string }) => void
}

export interface MergeResult {
  url: string
  sizeBytes: number
  durationSeconds: number
}

/**
 * Concatenate videos in the given order and return a public URL.
 *
 * Strategy:
 *  1. Download each URL into a temp dir.
 *  2. Probe each via `ffmpeg -i` output parsing.
 *  3. If all videos share codec/resolution/fps, use concat demuxer (no re-encode).
 *  4. Otherwise, normalize each to H.264 yuv420p AAC 30fps, then concat.
 *  5. Upload merged file to tmpfiles.org.
 *  6. Delete temp files.
 */
export async function mergeVideos(opts: MergeOptions): Promise<MergeResult> {
  const { urls, outName } = opts
  if (!urls || urls.length === 0) {
    throw new Error('NO_INPUT_URLS')
  }
  if (urls.length === 1) {
    throw new Error('NEED_AT_LEAST_TWO_VIDEOS')
  }

  const ffmpegBin = await resolveFfmpegPath()

  const safeOutName = (outName || 'merged').replace(/[^A-Za-z0-9._-]/g, '_').replace(/^\.+/, '').slice(0, 80) || 'merged'
  const jobDir = join(tmpdir(), `mcp-merge-${randomUUID()}`)
  await mkdir(jobDir, { recursive: true })

  const tempFiles: string[] = []
  let totalDownloaded = 0
  try {
    // 1. Download all
    for (let i = 0; i < urls.length; i++) {
      opts.onProgress?.({
        stage: 'downloading',
        progress: Math.round((i / urls.length) * 20),
        message: `تنزيل المقطع ${i + 1} من ${urls.length}`,
      })
      const ext = guessExt(urls[i])
      const dest = join(jobDir, `src-${String(i + 1).padStart(3, '0')}.${ext}`)
      const remainingBytes = MAX_TOTAL_SOURCE_BYTES - totalDownloaded
      if (remainingBytes <= 0) throw new Error('combined source videos exceed the 1 GB total limit')
      const downloadedBytes = await downloadTo(urls[i], dest, Math.min(MAX_SOURCE_VIDEO_BYTES, remainingBytes))
      totalDownloaded += downloadedBytes
      tempFiles.push(dest)
    }

    // 2. Probe all
    opts.onProgress?.({ stage: 'probing', progress: 25, message: 'تحليل خصائص المقاطع' })
    const probes = await Promise.all(tempFiles.map((p) => probeVideo(p, ffmpegBin)))

    // 3. Decide strategy
    const first = probes[0]
    const allSame = probes.every(
      (p) =>
        p.codec === first.codec &&
        p.width === first.width &&
        p.height === first.height &&
        p.pixFmt === first.pixFmt &&
        Math.abs(p.fps - first.fps) < 1,
    )

    const listFile = join(jobDir, 'concat-list.txt')

    if (allSame) {
      opts.onProgress?.({
        stage: 'concat-fast',
        progress: 35,
        message: 'الدمج السريع (بدون إعادة ترميز)',
      })
      // concat demuxer requires single-quote escaping
      await writeFile(
        listFile,
        tempFiles.map((f) => `file '${f.replace(/'/g, "'\\''")}'`).join('\n') + '\n',
        'utf8',
      )

      const outFile = join(jobDir, `${safeOutName}.mp4`)
      const result = await runFFmpeg(ffmpegBin, [
        '-f', 'concat', '-safe', '0',
        '-i', listFile,
        '-c', 'copy',
        '-movflags', '+faststart',
        outFile,
      ])
      if (result.code !== 0) {
        throw new Error(`ffmpeg concat-copy failed: ${result.stderr.slice(0, 400)}`)
      }
      return await finalize(outFile, outName, probes, opts)
    } else {
      opts.onProgress?.({
        stage: 'normalize',
        progress: 35,
        message: 'تطبيع المقاطع قبل الدمج (H.264/AAC)',
      })
      // Re-encode each to a normalized intermediate
      const normalized: string[] = []
      const targetH = Math.max(...probes.map((p) => p.height))
      const targetW = Math.round((targetH * 16) / 9)
      for (let i = 0; i < tempFiles.length; i++) {
        const out = join(jobDir, `norm-${String(i + 1).padStart(3, '0')}.mp4`)
        const r = await runFFmpeg(ffmpegBin, [
          '-i', tempFiles[i],
          '-vf', `scale=${targetW}:${targetH}:force_original_aspect_ratio=decrease,pad=${targetW}:${targetH}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30`,
          '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
          '-pix_fmt', 'yuv420p',
          '-c:a', 'aac', '-b:a', '128k', '-ar', '48000', '-ac', '2',
          '-r', '30',
          out,
        ])
        if (r.code !== 0) {
          throw new Error(`ffmpeg normalize failed for clip ${i + 1}: ${r.stderr.slice(0, 400)}`)
        }
        normalized.push(out)
        opts.onProgress?.({
          stage: 'normalize',
          progress: 35 + Math.round(((i + 1) / tempFiles.length) * 30),
          message: `تطبيع المقطع ${i + 1} من ${tempFiles.length}`,
        })
      }

      await writeFile(
        listFile,
        normalized.map((f) => `file '${f.replace(/'/g, "'\\''")}'`).join('\n') + '\n',
        'utf8',
      )

      const outFile = join(jobDir, `${outName || 'merged'}.mp4`)
      const result = await runFFmpeg(ffmpegBin, [
        '-f', 'concat', '-safe', '0',
        '-i', listFile,
        '-c', 'copy',
        '-movflags', '+faststart',
        outFile,
      ])
      if (result.code !== 0) {
        throw new Error(`ffmpeg concat-final failed: ${result.stderr.slice(0, 400)}`)
      }
      return await finalize(outFile, outName, probes, opts)
    }
  } finally {
    // Always clean up
    await rm(jobDir, { recursive: true, force: true }).catch(() => {})
  }
}

async function finalize(
  outFile: string,
  outName: string | undefined,
  probes: ProbeResult[],
  opts: MergeOptions,
): Promise<MergeResult> {
  opts.onProgress?.({ stage: 'uploading', progress: 80, message: 'رفع النتيجة' })
  const st = await stat(outFile)
  if (st.size === 0) {
    throw new Error('merged file is empty')
  }
  const safeFilename = (outName || 'merged').replace(/[^A-Za-z0-9._-]/g, '_').replace(/^\.+/, '').slice(0, 80) || 'merged'
  const url = await uploadToHost(outFile, `${safeFilename}.mp4`)
  opts.onProgress?.({ stage: 'done', progress: 100, message: 'اكتمل الدمج' })
  const uploadResult: UploadResult = { url }
  void uploadResult
  return {
    url,
    sizeBytes: st.size,
    durationSeconds: probes.reduce((a, p) => a + p.duration, 0),
  }
}

function guessExt(url: string): string {
  const m = url.split('?')[0].match(/\.(mp4|mov|mkv|webm|avi|m4v|ts|flv)(?:$)/i)
  if (m) return m[1].toLowerCase()
  return 'mp4'
}
