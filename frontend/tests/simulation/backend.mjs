/** Talks to `backend/scripts/voice_simulator_backend.py`: the real API with scripted AI services. */
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../../backend/', import.meta.url));

/** `englishOnly`: the other four voices are switched off, as they are on the live site. */
export function startBackend({ englishOnly = false } = {}) {
  const python = process.env.PYTHON ?? `${root}.venv/bin/python`;
  const child = spawn(python, ['scripts/voice_simulator_backend.py', ...(englishOnly ? ['--english-only'] : [])], { cwd: root, stdio: ['pipe', 'pipe', 'ignore'] });
  const waiting = new Map();
  let nextId = 1;
  let ready;
  let failed;
  const started = new Promise((resolve, reject) => { ready = resolve; failed = reject; });
  child.on('error', failed);
  child.on('exit', (code) => {
    failed(new Error(`the simulator backend ended with code ${code}`));
    for (const { reject } of waiting.values()) reject(new Error('the simulator backend ended'));
  });
  createInterface({ input: child.stdout }).on('line', (line) => {
    const message = JSON.parse(line);
    if (message.ready) ready();
    else {
      waiting.get(message.id).resolve(message);
      waiting.delete(message.id);
    }
  });
  return {
    started,
    stop: () => child.stdin.end(),
    /** Resolves to {status, body, used}, `used` being the faults that really happened. */
    call: (job) => new Promise((resolve, reject) => {
      const id = nextId++;
      waiting.set(id, { resolve, reject });
      child.stdin.write(`${JSON.stringify({ id, ...job })}\n`);
    }),
  };
}
