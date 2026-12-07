// Each node runs in an AudioContext with the indicated sample rate.
class ConversationCapture extends AudioWorkletProcessor {
  frame = new Int16Array(480);
  used = 0;
  stopped = false;

  constructor() {
    super();
    this.port.onmessage = ({ data }) => { if (data === 'stop') this.stopped = true; };
  }

  process(inputs) {
    if (this.stopped) return false;
    const input = inputs[0]?.[0];
    if (input) for (const sample of input) {
      const value = Math.max(-1, Math.min(1, sample));
      this.frame[this.used++] = Math.round(value * (value < 0 ? 32768 : 32767));
      if (this.used === this.frame.length) {
        this.port.postMessage(this.frame, [this.frame.buffer]);
        this.frame = new Int16Array(480);
        this.used = 0;
      }
    }
    return true;
  }
}

class ConversationPlayback extends AudioWorkletProcessor {
  // Mono, 24 kHz. A complete verified turn is bounded to 30 seconds upstream.
  ring = new Int16Array(24000 * 30);
  read = 0;
  write = 0;
  used = 0;
  sealed = false;
  started = false;
  stopped = false;

  constructor() {
    super();
    this.port.onmessage = ({ data }) => {
      if (data === 'stop') {
        this.stopped = true;
        this.used = 0;
        this.ring = new Int16Array(0);
        return;
      }
      if (this.stopped) return;
      if (data === 'finish') { this.sealed = true; return; }
      if (data === 'clear' || !(data instanceof Int16Array) || data.length > this.ring.length - this.used) {
        this.used = this.read = this.write = 0;
        this.sealed = this.started = false;
        if (data !== 'clear') this.port.postMessage('overflow');
        return;
      }
      const first = Math.min(data.length, this.ring.length - this.write);
      this.ring.set(data.subarray(0, first), this.write);
      this.ring.set(data.subarray(first), 0);
      this.write = (this.write + data.length) % this.ring.length;
      this.used += data.length;
    };
  }

  process(_, outputs) {
    if (this.stopped) return false;
    const output = outputs[0][0];
    const count = Math.min(output.length, this.used);
    output.fill(0);
    for (let i = 0; i < count; i++) {
      output[i] = this.ring[this.read] / 32768;
      this.read = (this.read + 1) % this.ring.length;
    }
    this.used -= count;
    if (count && !this.started) {
      this.started = true;
      this.port.postMessage('started');
    }
    if (this.sealed && !this.used) {
      this.port.postMessage('ended');
      this.stopped = true;
      return false;
    }
    return true;
  }
}
registerProcessor('infotrust-conversation-capture', ConversationCapture);
registerProcessor('infotrust-conversation-playback', ConversationPlayback);
