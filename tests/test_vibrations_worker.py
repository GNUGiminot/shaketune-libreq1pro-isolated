"""Synthetic CoreXY test, does not move or access any printer."""
import json,math,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
class VibrationsWorkerTests(unittest.TestCase):
    def test_both_corexy_directions_from_separate_recordings(self):
        import zstandard
        from shaketune.isolated_bridge import encode
        from shaketune.shaketune_config import ShakeTuneConfig
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);files=[]
            for angle in [45,135]:
                values=[]
                for step in range(20,201,10):
                    speed = step + 0.5
                    amplitude=30+90*math.exp(-((speed-90)/25)**2)
                    samples=[]
                    for i in range(4096):
                        t=i/3200.;x=amplitude*math.sin(2*math.pi*70*t)+10*math.sin(2*math.pi*110*t)
                        samples.append([t,x,.6*x if angle==45 else -.7*x,.15*x])
                    values.append({'name':f'vib_an{angle}_00sp{speed:.2f}_20261202'.replace('.', '_'),'samples':samples})
                path=root/f'axis-{angle}.stdata'
                raw=b''.join((json.dumps(x)+'\n').encode() for x in values)
                path.write_bytes(zstandard.ZstdCompressor().compress(raw));files.append(str(path))
            conf=ShakeTuneConfig(root,10,True,2,200,100);conf.klipper_folder=ROOT/'fixtures/klipper'
            out=root/'vibrations/result';out.parent.mkdir()
            request={'kind':'vibrations profile','config':encode(vars(conf)),'args':['corexy',3000,None],'kwargs':{},'output':str(out),'files':files}
            job=root/'job.json';job.write_text(json.dumps(request))
            p=subprocess.run([sys.executable,str(ROOT/'isolated_worker.py'),str(job)],capture_output=True,text=True,timeout=120)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr)
            self.assertGreater(out.with_suffix('.png').stat().st_size,1000)
            self.assertTrue(all(Path(f).exists() for f in files))
if __name__=='__main__':unittest.main()
