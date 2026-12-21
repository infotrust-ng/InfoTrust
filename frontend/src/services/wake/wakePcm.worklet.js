// Collects microphone audio into 80 ms frames for the wake model. The AudioContext
// already runs at 16 kHz, so the browser has resampled the microphone.
class InfoTrustWakePcm extends AudioWorkletProcessor {
  frame = new Float32Array(1280);
  used = 0;

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (channel) {
      for (const value of channel) {
        // openWakeWord expects 16-bit sample values.
        this.frame[this.used++] = Math.trunc(Math.max(-1, Math.min(1, value)) * 32767);
        if (this.used === this.frame.length) {
          this.port.postMessage(this.frame, [this.frame.buffer]);
          this.frame = new Float32Array(1280);
          this.used = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor('infotrust-wake-pcm', InfoTrustWakePcm);
