import wave, numpy as np, sys
def load(p):
    w=wave.open(p); n=w.getnframes(); d=np.frombuffer(w.readframes(n),dtype="<i2").astype(float)/32768
    return d, w.getframerate()
for i in (1,36,40,41,45,46,47,55,57,58,60,70,75,80,81):
    d,sr=load("sounds/%02d.wav"%i)
    rms=np.sqrt(np.mean(d**2)); peak=np.max(np.abs(d))
    # 频谱重心与主要峰
    S=np.abs(np.fft.rfft(d*np.hanning(len(d))))
    f=np.fft.rfftfreq(len(d),1/sr)
    cen=(S*f).sum()/S.sum()
    top=f[np.argsort(S)[-3:]]
    print("%2d rms=%.4f peak=%.2f cen=%5.0fHz peaks=%s"%(i,rms,peak,cen,np.round(top).astype(int)))
