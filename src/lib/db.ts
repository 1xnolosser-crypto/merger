import { PrismaClient } from '@prisma/client'
import { PrismaLibSQL } from '@prisma/adapter-libsql'

const globalForPrisma = globalThis as unknown as {
  prisma: PrismaClient | undefined
}

function createPrismaClient(): PrismaClient {
  const url = process.env.DATABASE_URL || process.env.TURSO_DATABASE_URL
  if (!url) {
    throw new Error('DATABASE_URL or TURSO_DATABASE_URL is not set')
  }
  const authToken =
    process.env.DATABASE_AUTH_TOKEN || process.env.TURSO_AUTH_TOKEN

  // PrismaLibSQL accepts the same Config object as @libsql/client's createClient.
  const adapter = new PrismaLibSQL({ url, authToken })
  return new PrismaClient({ adapter })
}

// Delay client construction until the first database operation. Next.js imports
// route modules while collecting build-time page data; creating Prisma here at
// module load makes a preview build fail when DATABASE_URL is not present in
// the build environment, even for routes explicitly marked force-dynamic.
function getPrismaClient(): PrismaClient {
  if (!globalForPrisma.prisma) {
    globalForPrisma.prisma = createPrismaClient()
  }
  return globalForPrisma.prisma
}

// Keep the existing db.apiKey / db.task call sites unchanged while deferring
// database URL validation and adapter initialization until a request uses db.
export const db = new Proxy({} as PrismaClient, {
  get(_target, property) {
    const client = getPrismaClient()
    const value = Reflect.get(client, property, client)
    return typeof value === 'function' ? value.bind(client) : value
  },
}) as PrismaClient
