import sys, types, glob, numpy as np, soundfile as sf, soxr
sys.path.insert(0, '/tmp/vr_pc/x')
import importlib.util
spec = importlib.util.spec_from_file_location('ref', '/tmp/vr_pc/x/pipecat/classifiers/voice/model.py')
ref = importlib.util.module_from_spec(spec); spec.loader.exec_module(ref)
sys.path.insert(0, sys.argv[1]); import reader
M = sys.argv[2]
r = ref.PipecatVoiceReaderModel(M, precision='int8') if 'model_dir' not in ref.PipecatVoiceReaderModel.__init__.__code__.co_varnames else ref.PipecatVoiceReaderModel(model_dir=M)
mine = reader.Reader(M)
worst = 0
for f in sorted(glob.glob('/tmp/vr_ctl/*.wav')):
    x, sr = sf.read(f, dtype='float32'); x = soxr.resample(x, sr, 16000)
    pcm = np.clip(np.round(x*32768), -32768, 32767).astype(np.int16)
    a = r.read(pcm.tobytes()); b, _ = mine.read(pcm.astype(np.float32)/32768)
    d = max([abs(a['tone'][t]-float(b['tone'][i])) for i,t in enumerate(reader.TONES)] + [abs(a[k]-float(b[k])) for k in reader.OUTPUTS[1:]])
    worst = max(worst, d); print(f.split('/')[-1], 'max|diff|', d)
print('WORST', worst)
