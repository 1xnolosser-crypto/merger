import { NextResponse } from 'next/server'
import {
  isAuthorizedBearerRequest,
  isAuthorizedStudioRequest,
  STUDIO_SESSION_COOKIE,
} from '@/lib/studio-auth'

export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'

export async function GET(req: Request) {
  if (!isAuthorizedStudioRequest(req)) {
    return NextResponse.json({ authenticated: false }, { status: 401 })
  }
  return NextResponse.json({ authenticated: true }, { headers: { 'Cache-Control': 'no-store' } })
}

export async function POST(req: Request) {
  let body: { token?: string }
  try {
    body = await req.json()
  } catch {
    return NextResponse.json({ error: 'Invalid JSON body.' }, { status: 400 })
  }
  if (typeof body.token !== 'string' || !body.token) {
    return NextResponse.json({ error: 'A bearer token is required.' }, { status: 400 })
  }

  const authRequest = new Request(req.url, {
    headers: { authorization: `Bearer ${body.token}` },
  })
  if (!isAuthorizedBearerRequest(authRequest)) {
    return NextResponse.json({ error: 'Invalid access token.' }, { status: 401 })
  }

  const response = NextResponse.json({ authenticated: true }, { headers: { 'Cache-Control': 'no-store' } })
  response.cookies.set(STUDIO_SESSION_COOKIE, body.token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'strict',
    path: '/',
    maxAge: 60 * 60 * 8,
  })
  return response
}

export async function DELETE() {
  const response = NextResponse.json({ authenticated: false }, { headers: { 'Cache-Control': 'no-store' } })
  response.cookies.set(STUDIO_SESSION_COOKIE, '', {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'strict',
    path: '/',
    maxAge: 0,
  })
  return response
}
