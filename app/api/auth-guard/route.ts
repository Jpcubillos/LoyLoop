import { NextResponse } from 'next/server';
import { checkAuthRateLimit } from '@/lib/auth-rate-limit';
import { BackendError, backendRequest, usesDjango } from '@/lib/backend/server';

const ALLOWED_ACTIONS = new Set(['login', 'signup', 'recovery', 'resend', 'mfa_challenge']);

export async function POST(request: Request) {
  if (request.headers.get('origin') !== new URL(request.url).origin) {
    return NextResponse.json({ ok: false }, { status: 403 });
  }
  const text = await request.text();
  if (text.length > 4096) {
    return NextResponse.json({ ok: false }, { status: 413 });
  }
  let body: { action?: unknown; email?: unknown };
  try {
    body = JSON.parse(text);
  } catch {
    return NextResponse.json({ ok: false }, { status: 400 });
  }
  const action = typeof body.action === 'string' && ALLOWED_ACTIONS.has(body.action) ? body.action : null;
  const email = typeof body.email === 'string' ? body.email.trim().toLowerCase() : '';
  if (!action || email.length > 254) {
    return NextResponse.json({ ok: false }, { status: 400 });
  }

  const limit = checkAuthRateLimit(action, email);
  if (!limit.allowed) {
    return NextResponse.json(
      { ok: false, message: 'Demasiados intentos. Espera unos minutos antes de volver a intentar.' },
      { status: 429, headers: { 'Cache-Control': 'no-store', 'Retry-After': String(limit.retryAfterSeconds) } }
    );
  }

  if (usesDjango) {
    try {
      await backendRequest('/auth/guard/', 'POST', { action, email });
    } catch (error) {
      if (error instanceof BackendError && error.status === 429) {
        return NextResponse.json(
          { ok: false, message: 'Demasiados intentos. Espera unos minutos antes de volver a intentar.' },
          { status: 429, headers: { 'Cache-Control': 'no-store' } }
        );
      }
    }
  }

  return NextResponse.json({ ok: true }, { headers: { 'Cache-Control': 'no-store' } });
}
