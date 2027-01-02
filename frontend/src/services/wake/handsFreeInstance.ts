import { HandsFree } from './handsFree';

let instance: HandsFree | null = null;

/** Reading `localStorage` throws when the browser blocks storage, and that must not stop the page. */
function pageStorage(): Storage | null {
  try {
    return localStorage;
  } catch {
    return null;
  }
}

/** The page's one hands-free switch. The model and its runtime load only when it is on. */
export function handsFree(): HandsFree {
  instance ??= new HandsFree({
    listen: (signal, events) => {
      import('./wakeMicrophone')
        .then(({ listenForWake }) => {
          if (!signal.aborted) listenForWake(signal, events);
        })
        .catch(() => events.onFailure('failed'));
    },
    now: () => performance.now(),
    storage: pageStorage(),
    userActivated: () => Boolean((navigator as Navigator & { userActivation?: { hasBeenActive: boolean } }).userActivation?.hasBeenActive),
  });
  return instance;
}
