import { cookies } from 'next/headers';
import { NextResponse } from 'next/server';
import { supabase } from '@/lib/supabase/client';
import { BackendError, SESSION_COOKIE, backendRequest, usesDjango } from '@/lib/backend/server';

export async function POST(request:Request) {
  if (!usesDjango) return NextResponse.json({ok:false},{status:503});
  if (request.headers.get('origin')!==new URL(request.url).origin) return NextResponse.json({ok:false},{status:403});
  const text=await request.text();
  if (text.length>16384) return NextResponse.json({ok:false},{status:413});
  let payload:{accessToken?:unknown; scope?:unknown; reason?:unknown};
  try { payload=JSON.parse(text); } catch { return NextResponse.json({ok:false},{status:400}); }
  const token = payload.accessToken;
  const response=NextResponse.json({ok:true});
  response.headers.set('Cache-Control','no-store');
  if (token===null) {
    const existing = (await cookies()).get(SESSION_COOKIE)?.value;
    if (existing) {
      const scope = payload.scope === 'global' ? 'global' : 'local';
      const reason = payload.reason === 'password_change' || payload.reason === 'recovery' ? payload.reason : 'logout';
      await backendRequest('/session/revoke/', 'POST', { scope, reason }, existing).catch(() => {});
    }
    response.cookies.delete(SESSION_COOKIE);
    return response;
  }
  if (typeof token!=='string' || token.length>8192 || !/^[A-Za-z0-9._-]+$/.test(token)) {
    return NextResponse.json({ok:false},{status:401});
  }
  const {data,error}=await supabase.auth.getUser(token);
  if (error || !data.user?.email_confirmed_at || data.user.is_anonymous) {
    return NextResponse.json({ok:false},{status:401});
  }
  try {
    await backendRequest('/session/', 'GET', undefined, token);
  } catch (err) {
    const status = err instanceof BackendError && err.status === 401 ? 401 : 503;
    const failed = NextResponse.json({ok:false},{status});
    failed.headers.set('Cache-Control','no-store');
    if (status === 401 && (await cookies()).get(SESSION_COOKIE)?.value) {
      failed.cookies.delete(SESSION_COOKIE);
    }
    return failed;
  }
  response.cookies.set(SESSION_COOKIE,token,{httpOnly:true,secure:process.env.NODE_ENV==='production',sameSite:'strict',path:'/',maxAge:3600});
  return response;
}
