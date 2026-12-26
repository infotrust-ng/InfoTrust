// Cuts the microphone and InfoTrust's own output into matching 32 ms frames at 16 kHz.
// Both arrive here already low-passed, at the rate of the AudioContext.
const FRAME = 512;

class InfoTrustConversation extends AudioWorkletProcessor {
  step = sampleRate / 16000;
  at = 0; // position of the next 16 kHz sample within the coming block
  last = [0, 0];
  frames = [new Float32Array(FRAME), new Float32Array(FRAME)];
  used = 0;

  process(inputs) {
    const mic = inputs[0]?.[0];
    if (!mic) return true;
    const blocks = [mic, inputs[1]?.[0]];
    const size = mic.length;
    for (; this.at < size; this.at += this.step) {
      const whole = Math.floor(this.at);
      const part = this.at - whole;
      blocks.forEach((block, i) => {
        const before = whole > 0 ? (block?.[whole - 1] ?? 0) : this.last[i];
        this.frames[i][this.used] = before + ((block?.[whole] ?? 0) - before) * part;
      });
      this.used += 1;
      if (this.used === FRAME) {
        const [heard, own] = this.frames;
        this.port.postMessage({ mic: heard, own }, [heard.buffer, own.buffer]);
        this.frames = [new Float32Array(FRAME), new Float32Array(FRAME)];
        this.used = 0;
      }
    }
    this.at -= size;
    this.last = blocks.map((block) => block?.[size - 1] ?? 0);
    return true;
  }
}
registerProcessor('infotrust-conversation', InfoTrustConversation);
