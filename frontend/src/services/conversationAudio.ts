/** A local duplex graph. The caller owns consent, session lifetime and the PCM destination. */
export async function openConversationAudio(
  signal: AbortSignal,
  onCapture: (frame: Int16Array) => void,
  onPlaybackStart: () => void,
  onError: () => void,
) {
  signal.throwIfAborted();
  let capture: AudioContext | undefined;
  let output: AudioContext | undefined;
  let stream: MediaStream | undefined;
  let input: AudioWorkletNode | undefined;
  let player: AudioWorkletNode | undefined;
  let closed = false;

  function clearPlayback() {
    if (!player) return;
    // Disconnect immediately even if older messages are still on the worklet port.
    player.disconnect();
    player.port.onmessage = null;
    player.port.postMessage('stop');
    player.port.close();
    player = undefined;
  }
  function close() {
    if (closed) return;
    closed = true;
    signal.removeEventListener('abort', close);
    clearPlayback();
    input?.disconnect();
    input?.port.postMessage('stop');
    input?.port.close();
    stream?.getTracks().forEach(track => track.stop());
    for (const ctx of [capture, output]) if (ctx) void ctx.close().catch(() => {});
  }
  function fail() {
    if (!closed) { close(); onError(); }
  }
  signal.addEventListener('abort', close, { once: true });

  try {
    capture = new AudioContext({ sampleRate: 16000, latencyHint: 'interactive' });
    output = new AudioContext({ sampleRate: 24000, latencyHint: 'interactive' });
    const module = new URL((import.meta.env?.BASE_URL ?? '/') + 'conversation-pcm.js', location.origin);
    await Promise.all([capture.resume(), output.resume(), capture.audioWorklet.addModule(module),
      output.audioWorklet.addModule(module)]);
    signal.throwIfAborted();
    stream = await navigator.mediaDevices.getUserMedia({ audio: {
      channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true,
    } });
    if (signal.aborted) { stream.getTracks().forEach(track => track.stop()); signal.throwIfAborted(); }
    for (const track of stream.getAudioTracks()) track.onended = fail;
    input = new AudioWorkletNode(capture, 'infotrust-conversation-capture', { channelCount: 1, channelCountMode: 'explicit' });
    input.onprocessorerror = fail;
    input.port.onmessage = ({ data }) => { if (!closed) onCapture(data); };
    capture.createMediaStreamSource(stream).connect(input).connect(capture.destination);
    return {
      close, clearPlayback,
      play(frames: Int16Array[], start?: () => void, end?: () => void) {
        clearPlayback();
        if (closed || !output) return;
        const node = new AudioWorkletNode(output, 'infotrust-conversation-playback', {
          numberOfInputs: 0, outputChannelCount: [1],
        });
        player = node;
        node.onprocessorerror = fail;
        node.port.onmessage = ({ data }) => {
          if (closed || player !== node) return;
          if (data === 'started') { onPlaybackStart(); start?.(); }
          if (data === 'ended') end?.();
          if (data === 'overflow') fail();
        };
        node.connect(output.destination);
        for (const frame of frames) node.port.postMessage(frame);
        node.port.postMessage('finish');
      },
    };
  } catch (error) { close(); throw error; }
}
