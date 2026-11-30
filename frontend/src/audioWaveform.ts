// A small envelope keeps the waveform independent of the original audio size.
export function waveformPeaks(channel: Float32Array, count = 256): number[] {
  const values = Array.from({ length: Math.min(count, channel.length) }, (_, index) => {
    const start = Math.floor(index * channel.length / Math.min(count, channel.length));
    const end = Math.floor((index + 1) * channel.length / Math.min(count, channel.length));
    let energy = 0;
    for (let sample = start; sample < end; sample++) energy += channel[sample] ** 2;
    return Math.sqrt(energy / Math.max(1, end - start));
  });
  const maximum = Math.max(.001, ...values);
  return values.map(value => Math.sqrt(value / maximum));
}

export function fitWaveform(peaks: number[], count: number): number[] {
  if (!peaks.length) return Array(count).fill(0);
  return Array.from({ length: count }, (_, index) => {
    const start = Math.floor(index * peaks.length / count);
    const end = Math.max(start + 1, Math.floor((index + 1) * peaks.length / count));
    let maximum = 0;
    for (let sample = start; sample < end; sample++) maximum = Math.max(maximum, peaks[sample] ?? 0);
    return Math.min(1, Math.max(0, maximum));
  });
}

type Envelope = { peaks: number[]; duration: number };
const cache = new Map<string, Promise<Envelope>>();
let decoding: Promise<unknown> = Promise.resolve();
export function loadWaveform(url: string): Promise<Envelope> {
  const existing = cache.get(url);
  if (existing) return existing;
  // Decode visible messages one at a time; don't hold several full recordings in memory.
  const result = decoding.catch(() => undefined).then(async () => {
    const response = await fetch(url, { credentials: 'include' });
    if (!response.ok) throw new Error('Audio unavailable');
    const bytes = await response.arrayBuffer();
    const context = new AudioContext();
    try {
      const audio = await context.decodeAudioData(bytes);
      return { peaks: waveformPeaks(audio.getChannelData(0)), duration: audio.duration };
    } finally { await context.close().catch(() => undefined); }
  });
  decoding = result;
  cache.set(url, result);
  void result.then(() => {
    while (cache.size > 64) cache.delete(cache.keys().next().value!);
  }, () => { if (cache.get(url) === result) cache.delete(url); });
  return result;
}
