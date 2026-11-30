import test from 'node:test';
import assert from 'node:assert/strict';
import { fitWaveform, waveformPeaks } from '../src/audioWaveform.ts';

test('audio envelope distinguishes silence, quiet speech and loud speech', () => {
  const channel = Float32Array.from([...Array(80).fill(0), ...Array(80).fill(.04), ...Array(80).fill(-.64)]);
  const peaks = waveformPeaks(channel, 3);
  assert.equal(peaks[0], 0);
  assert.ok(peaks[1] > 0 && peaks[1] < peaks[2]);
  assert.equal(peaks[2], 1);
  assert.deepEqual(waveformPeaks(new Float32Array()), []);
});
test('fitting the waveform preserves a short loud sound when the field shrinks', () => {
  assert.deepEqual(fitWaveform([0, 0, 1, 0, .3, 0], 2), [1, .3]);
  assert.deepEqual(fitWaveform([.2, 1], 4), [.2, .2, 1, 1]);
  assert.deepEqual(fitWaveform([], 3), [0, 0, 0]);
});
