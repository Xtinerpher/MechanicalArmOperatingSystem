const recognitionRate = 16000;
const chunkSize = 1600;

class SortingMicrophone extends AudioWorkletProcessor {
  constructor() {
    super();
    this.phase = 0;
    this.sum = 0;
    this.count = 0;
    this.offset = 0;
    this.chunk = new Float32Array(chunkSize);
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    // Average the native samples covered by each 16 kHz output sample.
    for (const sample of channel) {
      this.sum += sample;
      this.count++;
      this.phase += recognitionRate;
      if (this.phase < sampleRate) continue;
      this.chunk[this.offset++] = this.sum / this.count;
      this.phase -= sampleRate;
      this.sum = this.count = 0;
      if (this.offset === chunkSize) {
        this.port.postMessage(this.chunk, [this.chunk.buffer]);
        this.chunk = new Float32Array(chunkSize);
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor("sorting-microphone", SortingMicrophone);
