/**
 * The microphone of a voice conversation: open from the first tap until voice closes, so a
 * person can speak at any moment, also while InfoTrust is talking. Its sound is handed over
 * in short frames and stays on this device; the session uploads a part of it only once
 * speech is confirmed. Browser-only.
 */
import { outputBus, primeAudioContext } from './audioContext';
import workletUrl from './conversation.worklet.js?url&no-inline';

export interface MicEvents {
  /** 32 ms from the microphone, and what InfoTrust was playing in the same 32 ms. */
  onFrame: (mic: Float32Array, own: Float32Array) => void;
  /** The microphone stopped by itself: unplugged, or its permission withdrawn. */
  onLost: () => void;
}

export interface ConversationMic {
  /** Rejects when the microphone is refused or cannot start. */
  open(events: MicEvents): Promise<{ echoCancelled: boolean }>;
  close(): void;
}

export function createConversationMic(): ConversationMic | null {
  if (typeof AudioWorkletNode === 'undefined' || !navigator.mediaDevices?.getUserMedia) return null;
  let stream: MediaStream | null = null;
  let nodes: AudioNode[] = [];
  let worklet: AudioWorkletNode | null = null;
  let bus: AudioNode | null = null;
  let closed = false;

  const close = () => {
    closed = true;
    stream?.getTracks().forEach((track) => {
      track.onended = null;
      track.stop();
    });
    stream = null;
    if (worklet) {
      worklet.port.onmessage = null;
      worklet.port.close();
    }
    // The output bus outlives this microphone: detach only our branch of it.
    if (bus && nodes.length) bus.disconnect(nodes[nodes.length - 1]);
    nodes.forEach((node) => node.disconnect());
    nodes = [];
    worklet = null;
    bus = null;
  };

  return {
    close,
    async open({ onFrame, onLost }) {
      const context = primeAudioContext();
      // Asked for first, while the tap that opened voice still counts as one.
      const granted = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      stream = granted;
      const stillWanted = () => {
        if (!closed) return;
        granted.getTracks().forEach((track) => track.stop());
        throw new Error('closed');
      };
      try {
        stillWanted();
        if (!context) throw new Error('no audio');
        await context.audioWorklet.addModule(workletUrl);
        if (context.state === 'suspended') await context.resume();
        stillWanted();
        const lowPass = (input: AudioNode) => {
          // Fourth order, so that nothing above 8 kHz folds back into the speech.
          const parts = [0.54, 1.31].map((q) => new BiquadFilterNode(context, { type: 'lowpass', frequency: 7000, Q: 20 * Math.log10(q) }));
          input.connect(parts[0]).connect(parts[1]);
          return parts;
        };
        worklet = new AudioWorkletNode(context, 'infotrust-conversation', {
          numberOfInputs: 2,
          numberOfOutputs: 1,
          channelCount: 1,
          channelCountMode: 'explicit',
        });
        worklet.port.onmessage = ({ data }: MessageEvent<{ mic: Float32Array; own: Float32Array }>) => {
          if (!closed) onFrame(data.mic, data.own);
        };
        const source = context.createMediaStreamSource(granted);
        const [micIn, micOut] = lowPass(source);
        bus = outputBus(context);
        const [ownIn, ownOut] = lowPass(bus);
        micOut.connect(worklet, 0, 0);
        ownOut.connect(worklet, 0, 1);
        // Safari runs a worklet only when it leads somewhere. It outputs silence.
        worklet.connect(context.destination);
        nodes = [source, micIn, micOut, worklet, ownOut, ownIn];
        const [track] = granted.getAudioTracks();
        track.onended = onLost;
        return { echoCancelled: track.getSettings().echoCancellation !== false };
      } catch (error) {
        close();
        throw error;
      }
    },
  };
}
