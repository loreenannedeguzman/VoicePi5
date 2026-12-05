class VoicePiMicrophone extends AudioWorkletProcessor {
  constructor() {
    super();
    this.length = 0;
    this.samples = new Int16Array(2048);
    this.power = 0;
    this.active = 0;
  }

  process(input) {
    const samples = input[0]?.[0];
    if (!samples) return true;
    for (const raw of samples) {
      const value = Math.max(-1, Math.min(1, raw));
      this.power += value * value;
      this.samples[this.length++] = value < 0 ? value * 32768 : value * 32767;
      if (this.length === this.samples.length) {
        const rms = Math.sqrt(this.power / this.length);
        this.active = rms > .039 ? this.active + 1 : 0;
        const audio = this.samples.buffer;
        this.port.postMessage({ audio, speech: this.active === 3 }, [audio]);
        this.samples = new Int16Array(2048);
        this.length = 0;
        this.power = 0;
      }
    }
    return true;
  }
}

registerProcessor("voicepi-microphone", VoicePiMicrophone);
