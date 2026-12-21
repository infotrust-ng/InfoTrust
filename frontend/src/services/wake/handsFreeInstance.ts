import { HandsFree } from './handsFree';

let instance: HandsFree | null = null;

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
    storage: typeof localStorage === 'undefined' ? null : localStorage,
    userActivated: () => Boolean((navigator as Navigator & { userActivation?: { hasBeenActive: boolean } }).userActivation?.hasBeenActive),
  });
  return instance;
}
