import test from 'node:test';
import assert from 'node:assert';
import {
  __setSupabaseConfigForTests,
  consumeSessionFromUrl,
  ExternalAuthError,
  refreshExternalSession,
  signInWithPassword,
  signOutExternal,
  signUpWithPassword,
  supabaseConfig,
} from '../src/services/supabaseAuth.ts';

const CONFIG = { url: 'https://project.supabase.co', anonKey: 'anon-key' };

function withFetch(handler, run) {
  const original = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), init });
    return handler(String(url), init);
  };
  return Promise.resolve(run(calls)).finally(() => {
    globalThis.fetch = original;
  });
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

test('real account auth stays off unless both values are configured', () => {
  __setSupabaseConfigForTests(null);
  assert.equal(supabaseConfig(), null);
  __setSupabaseConfigForTests(CONFIG);
  assert.deepEqual(supabaseConfig(), CONFIG);
  __setSupabaseConfigForTests(undefined);
});

test('sign-in posts to Supabase and returns the session', async () => {
  __setSupabaseConfigForTests(CONFIG);
  try {
    await withFetch(
      () =>
        json({
          access_token: 'access',
          refresh_token: 'refresh',
          expires_in: 3600,
          user: { id: 'user-1', email: 'citizen@example.org' },
        }),
      async (calls) => {
        const session = await signInWithPassword('citizen@example.org', 'secret123');
        assert.equal(session.access_token, 'access');
        assert.equal(session.refresh_token, 'refresh');
        assert.equal(session.expires_in, 3600);
        assert.equal(session.user_id, 'user-1');
        assert.equal(session.email, 'citizen@example.org');

        const { url, init } = calls[0];
        assert.equal(url, 'https://project.supabase.co/auth/v1/token?grant_type=password');
        assert.equal(init.method, 'POST');
        assert.equal(init.headers.apikey, 'anon-key');
        assert.equal(init.headers.Authorization, undefined);
        assert.deepEqual(JSON.parse(init.body), {
          email: 'citizen@example.org',
          password: 'secret123',
        });
      }
    );
  } finally {
    __setSupabaseConfigForTests(undefined);
  }
});

test('sign-up without a session asks the citizen to confirm their email', async () => {
  __setSupabaseConfigForTests(CONFIG);
  try {
    await withFetch(
      () => json({ user: { id: 'user-1', email: 'new@example.org' }, session: null }),
      async (calls) => {
        const outcome = await signUpWithPassword('new@example.org', 'secret123');
        assert.equal(outcome.needsConfirmation, true);
        assert.equal(outcome.session, null);
        assert.match(calls[0].url, /\/auth\/v1\/signup$/);
        assert.deepEqual(JSON.parse(calls[0].init.body), {
          email: 'new@example.org',
          password: 'secret123',
        });
      }
    );
  } finally {
    __setSupabaseConfigForTests(undefined);
  }
});

test('sign-up with an immediate session signs the account in', async () => {
  __setSupabaseConfigForTests(CONFIG);
  try {
    await withFetch(
      () =>
        json({
          session: {
            access_token: 'a',
            refresh_token: 'r',
            expires_in: 3600,
            user: { id: 'u', email: 'new@example.org' },
          },
        }),
      async () => {
        const outcome = await signUpWithPassword('new@example.org', 'secret123');
        assert.equal(outcome.needsConfirmation, false);
        assert.equal(outcome.session?.access_token, 'a');
      }
    );
  } finally {
    __setSupabaseConfigForTests(undefined);
  }
});

test('refresh exchanges the refresh token', async () => {
  __setSupabaseConfigForTests(CONFIG);
  try {
    await withFetch(
      () => json({ access_token: 'new-access', refresh_token: 'new-refresh', expires_in: 3600 }),
      async (calls) => {
        const session = await refreshExternalSession('old-refresh');
        assert.equal(session.access_token, 'new-access');
        assert.match(calls[0].url, /grant_type=refresh_token/);
        assert.deepEqual(JSON.parse(calls[0].init.body), { refresh_token: 'old-refresh' });
      }
    );
  } finally {
    __setSupabaseConfigForTests(undefined);
  }
});

test('Supabase errors become typed, readable failures', async () => {
  __setSupabaseConfigForTests(CONFIG);
  try {
    await withFetch(
      () => json({ msg: 'Invalid login credentials', error_code: 'invalid_credentials' }, 400),
      async () => {
        await assert.rejects(signInWithPassword('a@b.c', 'wrong'), (error) => {
          assert.ok(error instanceof ExternalAuthError);
          assert.equal(error.message, 'Invalid login credentials');
          assert.equal(error.code, 'invalid_credentials');
          assert.equal(error.status, 400);
          return true;
        });
      }
    );
  } finally {
    __setSupabaseConfigForTests(undefined);
  }
});

test('a network failure is reported without throwing a raw TypeError', async () => {
  __setSupabaseConfigForTests(CONFIG);
  try {
    await withFetch(
      () => {
        throw new TypeError('fetch failed');
      },
      async () => {
        await assert.rejects(signInWithPassword('a@b.c', 'secret123'), (error) => {
          assert.ok(error instanceof ExternalAuthError);
          assert.equal(error.code, 'NETWORK_ERROR');
          return true;
        });
      }
    );
  } finally {
    __setSupabaseConfigForTests(undefined);
  }
});

test('remote logout never throws', async () => {
  __setSupabaseConfigForTests(CONFIG);
  try {
    await withFetch(
      () => json({ message: 'boom' }, 500),
      async (calls) => {
        await signOutExternal('access');
        assert.match(calls[0].url, /\/auth\/v1\/logout$/);
        assert.equal(calls[0].init.headers.Authorization, 'Bearer access');
      }
    );
  } finally {
    __setSupabaseConfigForTests(undefined);
  }
});

test('sign-up sends the confirmation redirect back to this origin', async () => {
  __setSupabaseConfigForTests(CONFIG);
  try {
    await withFetch(
      () => json({ user: { id: 'u' }, session: null }),
      async (calls) => {
        await signUpWithPassword('new@example.org', 'secret123', 'https://infotrust.ng');
        const url = new URL(calls[0].url);
        assert.equal(url.pathname, '/auth/v1/signup');
        assert.equal(url.searchParams.get('redirect_to'), 'https://infotrust.ng');
      }
    );
  } finally {
    __setSupabaseConfigForTests(undefined);
  }
});

test('confirmation redirect tokens become a session, and their hash can be cleared', () => {
  const ok = consumeSessionFromUrl(
    'https://infotrust.ng/#access_token=access&refresh_token=refresh&expires_in=3600&type=signup'
  );
  assert.equal(ok.error, null);
  assert.equal(ok.session?.access_token, 'access');
  assert.equal(ok.session?.refresh_token, 'refresh');
  assert.equal(ok.session?.expires_in, 3600);

  const expired = consumeSessionFromUrl(
    'https://infotrust.ng/#error=access_denied&error_description=Email+link+is+invalid+or+has+expired'
  );
  assert.equal(expired.session, null);
  assert.match(expired.error, /invalid or has expired/);

  assert.equal(consumeSessionFromUrl('https://infotrust.ng/').session, null);
  assert.equal(consumeSessionFromUrl('not a url').session, null);
});

test('when unconfigured, every operation fails closed', async () => {
  __setSupabaseConfigForTests(null);
  try {
    await assert.rejects(signInWithPassword('a@b.c', 'x'), (error) => {
      assert.equal(error.code, 'AUTH_NOT_CONFIGURED');
      return true;
    });
    await signOutExternal('access'); // no-op
  } finally {
    __setSupabaseConfigForTests(undefined);
  }
});
